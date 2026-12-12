# desktop_widget：自动接口快照

由全局更新生成；仅记录当前源码结构，不承诺业务语义或运行验收。默认参数值以源码/人工工具卡为准。列出的文件级函数也可能是内部实现，不自动成为公共 API。

权威目录：`desktop_widget`

## 相对已审查基线的变化

无源码变化。

## Python 声明

- `LogCursor.__init__(self)` — [app_windows.py:34](desktop_widget/app_windows.py#L34)
- `LogCursor.read(self, path)` — [app_windows.py:39](desktop_widget/app_windows.py#L39)
- `log_records(block)` — [app_windows.py:76](desktop_widget/app_windows.py#L76)
- `log_tail(path)` — [app_windows.py:86](desktop_widget/app_windows.py#L86)
- `observed_tabs(events, launched, now, *, tabs=…)` — [app_windows.py:91](desktop_widget/app_windows.py#L91)
- `app_windows(history=…)` — [app_windows.py:214](desktop_widget/app_windows.py#L214)
- `control_fetch(config, paused)` — [control.py:8](desktop_widget/control.py#L8)
- `main(argv=…)` — [control.py:28](desktop_widget/control.py#L28)
- `panel_config(root)` — [panel_config.py:6](desktop_widget/panel_config.py#L6)
- `read(path)` — [snapshot.py:20](desktop_widget/snapshot.py#L20)
- `alive(pid)` — [snapshot.py:25](desktop_widget/snapshot.py#L25)
- `projects(root, config=…)` — [snapshot.py:32](desktop_widget/snapshot.py#L32)
- `formula_new_count(script)` — [snapshot.py:41](desktop_widget/snapshot.py#L41)
- `command_files(root, *, paper=…)` — [snapshot.py:51](desktop_widget/snapshot.py#L51)
- `row(id, group, label, title, state, detail=…, **kw)` — [snapshot.py:69](desktop_widget/snapshot.py#L69)
- `db_rows(path, sql, params=…)` — [snapshot.py:74](desktop_widget/snapshot.py#L74)
- `active_workflows(data, active_turns)` — [snapshot.py:82](desktop_widget/snapshot.py#L82)
- `app_status(history=…)` — [snapshot.py:101](desktop_widget/snapshot.py#L101)
- `formula_row(config, data, observation)` — [snapshot.py:128](desktop_widget/snapshot.py#L128)
- `manual_rows(catalog)` — [snapshot.py:186](desktop_widget/snapshot.py#L186)
- `clock(value)` — [snapshot.py:215](desktop_widget/snapshot.py#L215)
- `fetch_status(config)` — [snapshot.py:222](desktop_widget/snapshot.py#L222)
- `paper_rows(root, rows, ended, warnings, observation)` — [snapshot.py:246](desktop_widget/snapshot.py#L246)
- `question_rows(root, rows, ended, warnings)` — [snapshot.py:300](desktop_widget/snapshot.py#L300)
- `desktop_turn_running(task)` — [snapshot.py:316](desktop_widget/snapshot.py#L316)
- `cli_rows(folder, group, rows, ended, warnings)` — [snapshot.py:339](desktop_widget/snapshot.py#L339)
- `lock_held(path)` — [snapshot.py:384](desktop_widget/snapshot.py#L384)
- `host_row(folder)` — [snapshot.py:394](desktop_widget/snapshot.py#L394)
- `snapshot(root=…, question_root=…, *, panel=…)` — [snapshot.py:444](desktop_widget/snapshot.py#L444)
- `event(name, stamp, tab=…, trace=…, **detail)` — [tests/test_app_windows.py:10](desktop_widget/tests/test_app_windows.py#L10)
- `runtime(stamp, line)` — [tests/test_app_windows.py:18](desktop_widget/tests/test_app_windows.py#L18)
- `AppWindows.test_interleaved_stages_reuse_and_expired_evidence(self)` — [tests/test_app_windows.py:23](desktop_widget/tests/test_app_windows.py#L23)
- `AppWindows.test_answer_reading_tool_interleave_and_final_extraction(self)` — [tests/test_app_windows.py:40](desktop_widget/tests/test_app_windows.py#L40)
- `AppWindows.test_sustained_heartbeat_does_not_refresh_generation_or_authorization_evidence(self)` — [tests/test_app_windows.py:56](desktop_widget/tests/test_app_windows.py#L56)
- `AppWindows.test_unresponsive_recovery_and_login_on_retained_failed_tab(self)` — [tests/test_app_windows.py:67](desktop_widget/tests/test_app_windows.py#L67)
- `AppWindows.test_completion_reclamation_and_partial_rotated_log(self)` — [tests/test_app_windows.py:84](desktop_widget/tests/test_app_windows.py#L84)
- `AppWindows.test_partial_line_rotation_and_session_restart_in_live_monitor(self)` — [tests/test_app_windows.py:98](desktop_widget/tests/test_app_windows.py#L98)
- `PanelBoundaries.test_control_sends_only_explicit_p1_action(self)` — [tests/test_panel_boundaries.py:13](desktop_widget/tests/test_panel_boundaries.py#L13)
- `PanelBoundaries.test_active_workflows_reconciles_sending_rows_with_browser(self)` — [tests/test_panel_boundaries.py:25](desktop_widget/tests/test_panel_boundaries.py#L25)
- `PanelBoundaries.test_health_requires_real_count(self)` — [tests/test_panel_boundaries.py:52](desktop_widget/tests/test_panel_boundaries.py#L52)
- `PanelBoundaries.test_existing_fetch_control_persists_intent_before_dispatch(self)` — [tests/test_panel_boundaries.py:71](desktop_widget/tests/test_panel_boundaries.py#L71)
- `PanelBoundaries.test_keeper_heartbeat_uses_no_writable_catalog(self)` — [tests/test_panel_boundaries.py:94](desktop_widget/tests/test_panel_boundaries.py#L94)
- `PanelSnapshotTest.setUp(self)` — [tests/test_panel_snapshot.py:16](desktop_widget/tests/test_panel_snapshot.py#L16)
- `PanelSnapshotTest.test_host_badge_counts_only_confirmed_local_requests(self)` — [tests/test_panel_snapshot.py:28](desktop_widget/tests/test_panel_snapshot.py#L28)
- `PanelSnapshotTest.test_default_and_panel_do_not_collect_retired_workflows(self)` — [tests/test_panel_snapshot.py:69](desktop_widget/tests/test_panel_snapshot.py#L69)
- `PanelSnapshotTest.test_manual_marks_and_fetch_receipts_are_read_only(self)` — [tests/test_panel_snapshot.py:86](desktop_widget/tests/test_panel_snapshot.py#L86)
- `PanelSnapshotTest.test_formula_app_health_and_local_work_are_independent(self)` — [tests/test_panel_snapshot.py:112](desktop_widget/tests/test_panel_snapshot.py#L112)
- `PanelSnapshotTest.test_unavailable_fetch_does_not_hide_app_or_enable_a_control(self)` — [tests/test_panel_snapshot.py:149](desktop_widget/tests/test_panel_snapshot.py#L149)
- `PanelSnapshotTest.test_desktop_job_counts_only_the_live_registered_turn(self)` — [tests/test_panel_snapshot.py:156](desktop_widget/tests/test_panel_snapshot.py#L156)
- `WindowHistory.__init__(self)` — [web_watch.py:11](desktop_widget/web_watch.py#L11)
- `WindowHistory.advance(self, now=…)` — [web_watch.py:17](desktop_widget/web_watch.py#L17)
- `WindowHistory.snapshot(self, path, launched, now)` — [web_watch.py:27](desktop_widget/web_watch.py#L27)
- `sample_interval(tabs, now)` — [web_watch.py:36](desktop_widget/web_watch.py#L36)
- `watch()` — [web_watch.py:56](desktop_widget/web_watch.py#L56)

## 文件 SHA-256

```json
{
  "README.md": "02a849abb75871bb21d4444da62fa6518fddf58331b92362be4cda11d8bf85af",
  "TaskPanel.swift": "0f04c432aed030498a9fb270054f6950aada3e0395c189997d5f64569b353f62",
  "__init__.py": "078975e13a62652e925d3c196677526ca623e526ba3ee1985870ae67e0e2ca8f",
  "api.py": "eec65b732bc369c5216bb8eecc31191b7950850b19f47f8158353ea537d5bd3e",
  "app_windows.py": "96655a6fad109c1288143cb23b2be498f22cb7c4490544aa55cf1419bf0af800",
  "control.py": "8dfa631eb584cdf587e0e1f9d8edc3cef0607cb5db1e4c705aecdbda46676794",
  "interface.json": "1e728c87f6ae0544e96f01218c8a4d9ed521ccc946b1c3a8d3cc85abfe607d49",
  "panel_config.py": "19f58a24ab4b2fcb19112b6b079de2b67548f78b2ce0878ebfb5bd969dd7b71a",
  "pyproject.toml": "880bd4217f68e6f86c91e80649deb6594dfdda681363db590ebf04c57956577f",
  "snapshot.py": "e02012349409e1477e310a0f40e94d1ad7dc37645c8a4db3b9f03f7baf582a69",
  "tests/__init__.py": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "tests/test_app_windows.py": "3bdacf639bec232feabbad5d723a8e194f3a184f0b2709e6aaba2bd5293e4564",
  "tests/test_panel_boundaries.py": "8e36bfb360138d807f7d08a53a025831a26c6c64beba1ba765033ead61eacd7c",
  "tests/test_panel_snapshot.py": "3bab65b39cf030bdc08bbf91d6b3b7b96867d7cf88888d400b3a7bd8fa7225f5",
  "web_watch.py": "40a6924fd7cfd9e5f2b78b8d23eee60d40407cac6076960ce048015f79940328",
  "启动任务面板.command": "839c888467c0842f01bb9baff51e2b5d679dd990b6265d0843e906784fb3a469"
}
```
