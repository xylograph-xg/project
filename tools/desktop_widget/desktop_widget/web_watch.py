"""Low-cost Web-only observations for the visible task pane."""
import json
import os
import time
from pathlib import Path

from .app_windows import LogCursor, log_records, observed_tabs


class WindowHistory:
    def __init__(self):
        self.cursor = LogCursor()
        self.path = Path.home() / 'Library/Application Support/Codex Web GPT/logs/launcher.jsonl'
        self.launched = None
        self.tabs = {}

    def advance(self, now=None):
        block, reset = self.cursor.read(self.path)
        if reset:
            self.tabs.clear()
        if block and self.launched is not None:
            observed_tabs(log_records(block), self.launched, time.time() if now is None else now, tabs=self.tabs)
        return reset or any(marker in block for marker in (
            b'stage=file_attachment started', b'-file-attachment-complete ',
            b'-send-accepted ', b'-turn-completed ', b'browser.turn_ended', b'browser.failed_tab_preserved'))

    def snapshot(self, path, launched, now):
        if (self.path, self.launched) != (path, launched):
            self.path, self.launched = path, launched
            self.cursor = LogCursor()
            self.tabs.clear()
        self.advance()
        return observed_tabs((), launched, now, tabs=self.tabs)


def sample_interval(tabs, now):
    interval = 20
    for tab in tabs:
        if tab['terminal']:
            continue
        if tab['state'] == '上传附件中':
            return 1
        sent = tab.get('sentAt')
        if sent is None or tab['state'] == '待观测':
            continue
        elapsed = max(0, now - sent)
        # Rounded P10/P50/P90 from paired send-accepted and turn-completed events.
        for upper, period in ((80, 12), (200, 4), (500, 6), (float('inf'), 15)):
            if elapsed < upper:
                # Reassess at the next band boundary even if the period spans it.
                interval = min(interval, period, max(1, upper - elapsed))
                break
    return interval


def watch():
    from .snapshot import app_status
    history = WindowHistory()
    parent = os.getppid()
    deadline = 0
    while parent != 1 and os.getppid() == parent:
        urgent = history.advance()
        if urgent or time.monotonic() >= deadline:
            status = app_status(history)
            interval = sample_interval(status['formulaAppWindows'].get('tabs', []), time.time())
            status['webInterval'] = interval
            print(json.dumps(status, ensure_ascii=False), flush=True)
            deadline = time.monotonic() + interval
        time.sleep(min(1, max(0, deadline - time.monotonic())))


if __name__ == '__main__':
    try:
        watch()
    except BrokenPipeError:
        pass
