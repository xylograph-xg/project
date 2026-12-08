import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from desktop_widget.app_windows import log_tail, observed_tabs


def event(name, stamp, tab=None, trace=None, **detail):
    if tab:
        detail['tabId'] = tab
    if trace:
        detail['traceId'] = trace
    return dict(event=name, at=f'1970-01-01T00:00:{stamp:02d}Z', detail=detail)


def runtime(stamp, line):
    return event('runtime.daemon_stdout', stamp, line=line)


class AppWindows(unittest.TestCase):
    def test_interleaved_stages_reuse_and_expired_evidence(self):
        events = [event('browser.tab_created', 1, 'a', 'first'),
                  event('browser.tab_created', 2, 'b', 'other'),
                  runtime(3, 'browser turn first stage=file_attachment started'),
                  runtime(3, 'broker trace=other queued call=call_b tool=view_image'),
                  runtime(4, 'broker trace=other delivered call=call_b path=waiter'),
                  event('browser.turn_heartbeat', 5, trace='first')]
        sample = lambda now: {t['id']: t['state'] for t in observed_tabs(events, 0, now)}
        self.assertEqual(sample(6), {'a': '上传附件中', 'b': '执行工具'})
        self.assertEqual(sample(65), {'a': '上传附件中', 'b': '待观测'})
        events.extend([event('browser.tab_reused', 8, 'a', 'next'),
                       event('browser.tab_released', 9, 'a', 'first'),
                       runtime(10, 'broker trace=other completed call=call_b pending=0'),
                       event('browser.turn_authentication_blocked', 11, 'a', 'next')])
        self.assertEqual(sample(12), {'a': '等待登录', 'b': '等待回答'})
        self.assertEqual(observed_tabs(events, 12, 13), [])

    def test_answer_reading_tool_interleave_and_final_extraction(self):
        events = [event('browser.tab_created', 1, 'a', 'one')]
        def checkpoint(t, name):
            return runtime(t, f'browser diagnostic trace=one checkpoint=1-{name} ok')
        for item, expected in [
                (checkpoint(2, 'file-attachment-complete'), '附件已就绪，等待发送'),
                (checkpoint(3, 'send-accepted'), '已发送，等待回答'),
                (checkpoint(4, 'response-visible'), '回答已出现，读取中'),
                (runtime(5, 'broker trace=one delivered call=abc'), '执行工具'),
                (runtime(6, 'broker trace=one completed call=abc'), '回答已出现，读取中'),
                (checkpoint(7, 'response-stalled-60s'), '等待回答'),
                (checkpoint(8, 'turn-completed'), '已提取最终回答'),
                (event('browser.tab_completed', 9, 'a', 'one', status='completed'), '已提取最终回答')]:
            events.append(item)
            self.assertEqual(observed_tabs(events, 0, 10)[0]['state'], expected)

    def test_sustained_heartbeat_does_not_refresh_generation_or_authorization_evidence(self):
        events = [event('browser.tab_created', 1, 'a', 'one'),
                  runtime(2, 'browser turn one submission accepted evidence=generation_running'),
                  event('browser.turn_heartbeat', 30, trace='one')]
        self.assertEqual(observed_tabs(events, 0, 6)[0]['state'], '已观测到生成')
        self.assertEqual(observed_tabs(events, 0, 31)[0]['state'], '已发送，等待回答')
        events.append(event('browser.tool_approval', 33, trace='one', pending=True))
        self.assertEqual(observed_tabs(events, 0, 35)[0]['state'], '等待工具批准')
        events.append(event('browser.tab_released', 38, 'a', 'one'))
        self.assertEqual(observed_tabs(events, 0, 39), [])

    def test_unresponsive_recovery_and_login_on_retained_failed_tab(self):
        events = [event('browser.tab_created', 1, 'a', 'one'),
                  event('browser.tab_unresponsive', 2, 'a', 'one')]
        self.assertEqual(observed_tabs(events, 0, 3)[0]['state'], '页面无响应')
        self.assertEqual(observed_tabs(events, 0, 63)[0]['state'], '待观测')
        events.append(event('browser.tab_responsive', 4, 'a', 'one'))
        self.assertFalse(observed_tabs(events, 0, 3)[0]['healthy'])
        self.assertTrue(observed_tabs(events, 0, 5)[0]['healthy'])
        self.assertFalse(observed_tabs(events, 0, 65)[0]['healthy'])
        events.extend([event('browser.failed_tab_preserved', 6, 'a', 'one'),
                       event('browser.turn_ended', 7, 'a', 'one', status='failed'),
                       event('browser.turn_authentication_blocked', 8, 'a', 'one'),
                       event('browser.tab_retained', 9, 'a', 'one')])
        self.assertEqual(observed_tabs(events, 0, 10)[0]['state'], '任务失败 · 登录受阻')
        events.append(event('browser.tab_reused', 11, 'a', 'two'))
        self.assertEqual(observed_tabs(events, 0, 12)[0]['state'], '准备任务页')

    def test_completion_reclamation_and_partial_rotated_log(self):
        events = [event('browser.tab_created', 1, 'a', 'one'),
                  event('browser.tab_completed', 2, 'a', 'one')]
        self.assertEqual(observed_tabs(events, 0, 4)[0]['state'], '任务已完成')
        events.append(event('browser.tab_created', 4, 'b', 'two', tabCount=5))
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'launcher.jsonl'
            path.with_suffix('.jsonl.1').write_text('bad\n' + json.dumps(events[0]) + '\n')
            path.write_text('\n'.join(json.dumps(e) for e in events[1:]) + '\n{"partial')
            tabs = observed_tabs(log_tail(path), 0, 5)
            self.assertEqual([t['id'] for t in tabs], ['b'])
            with patch('desktop_widget.app_windows.LOG_TAIL', 4):
                self.assertEqual(list(log_tail(path)), [])

    def test_partial_line_rotation_and_session_restart_in_live_monitor(self):
        from desktop_widget.web_watch import WindowHistory, sample_interval

        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'launcher.jsonl'
            def line(item):
                return (json.dumps(item) + '\n').encode()
            path.write_bytes(line(event('browser.tab_created', 1, 'a', 'one')))
            history = WindowHistory()
            read = lambda: history.snapshot(path, 0, 15)
            self.assertEqual(sample_interval(read(), 15), 20)
            upload = line(runtime(2, 'browser turn one stage=file_attachment started'))
            with path.open('ab') as stream:
                stream.write(upload[:-5])
            self.assertFalse(history.advance(15))
            with path.open('ab') as stream:
                stream.write(upload[-5:])
            self.assertTrue(history.advance(15))
            self.assertEqual(sample_interval(read(), 15), 1)
            path.rename(path.with_suffix('.jsonl.1'))
            path.write_bytes(line(runtime(3, 'browser diagnostic trace=one checkpoint=1-send-accepted ok')))
            tab, = read()
            self.assertEqual(tab['sentAt'], 3)
            self.assertEqual([sample_interval([tab], 3 + elapsed) for elapsed in (1,79,80,199,200,499,500)],
                             [12,1,4,1,6,1,15])
            self.assertEqual(sample_interval([dict(tab, terminal=True)], 15), 20)
            self.assertEqual(history.snapshot(path, 14, 15), [])
