# desktop_widget：自动接口快照

由全局更新生成；仅记录当前源码结构，不承诺业务语义或运行验收。默认参数值以源码/人工工具卡为准。列出的文件级函数也可能是内部实现，不自动成为公共 API。

权威目录：`desktop_widget`

## 相对已审查基线的变化

无源码变化。

## Python 声明

- `log_tail(path)` — [app_windows.py:29](desktop_widget/app_windows.py#L29)
- `observed_tabs(events, launched, now)` — [app_windows.py:56](desktop_widget/app_windows.py#L56)
- `app_windows()` — [app_windows.py:168](desktop_widget/app_windows.py#L168)
- `control_fetch(config, paused)` — [control.py:8](desktop_widget/control.py#L8)
- `main(argv=…)` — [control.py:28](desktop_widget/control.py#L28)
- `panel_config(root)` — [panel_config.py:6](desktop_widget/panel_config.py#L6)
- `read(path)` — [snapshot.py:17](desktop_widget/snapshot.py#L17)
- `alive(pid)` — [snapshot.py:22](desktop_widget/snapshot.py#L22)
- `projects(root)` — [snapshot.py:29](desktop_widget/snapshot.py#L29)
- `command_files(root, *, paper=…)` — [snapshot.py:38](desktop_widget/snapshot.py#L38)
- `row(id, group, label, title, state, detail=…, **kw)` — [snapshot.py:56](desktop_widget/snapshot.py#L56)
- `db_rows(path, sql)` — [snapshot.py:61](desktop_widget/snapshot.py#L61)
- `app_status()` — [snapshot.py:69](desktop_widget/snapshot.py#L69)
- `formula_row(config, data, observation)` — [snapshot.py:90](desktop_widget/snapshot.py#L90)
- `manual_rows(catalog)` — [snapshot.py:134](desktop_widget/snapshot.py#L134)
- `clock(value)` — [snapshot.py:163](desktop_widget/snapshot.py#L163)
- `fetch_status(config)` — [snapshot.py:170](desktop_widget/snapshot.py#L170)
- `paper_rows(root, rows, ended, warnings, observation)` — [snapshot.py:194](desktop_widget/snapshot.py#L194)
- `question_rows(root, rows, ended, warnings)` — [snapshot.py:248](desktop_widget/snapshot.py#L248)
- `snapshot(root=…, question_root=…, *, panel=…)` — [snapshot.py:264](desktop_widget/snapshot.py#L264)
- `event(name, stamp, tab=…, trace=…, **detail)` — [tests/test_app_windows.py:10](desktop_widget/tests/test_app_windows.py#L10)
- `runtime(stamp, line)` — [tests/test_app_windows.py:18](desktop_widget/tests/test_app_windows.py#L18)
- `AppWindows.test_interleaved_stages_reuse_and_expired_evidence(self)` — [tests/test_app_windows.py:23](desktop_widget/tests/test_app_windows.py#L23)
- `AppWindows.test_sustained_heartbeat_does_not_refresh_generation_or_authorization_evidence(self)` — [tests/test_app_windows.py:40](desktop_widget/tests/test_app_windows.py#L40)
- `AppWindows.test_unresponsive_recovery_and_login_on_retained_failed_tab(self)` — [tests/test_app_windows.py:51](desktop_widget/tests/test_app_windows.py#L51)
- `AppWindows.test_completion_reclamation_and_partial_rotated_log(self)` — [tests/test_app_windows.py:66](desktop_widget/tests/test_app_windows.py#L66)
- `PanelBoundaries.test_control_sends_only_explicit_p1_action(self)` — [tests/test_panel_boundaries.py:13](desktop_widget/tests/test_panel_boundaries.py#L13)
- `PanelBoundaries.test_health_requires_real_count(self)` — [tests/test_panel_boundaries.py:25](desktop_widget/tests/test_panel_boundaries.py#L25)
- `PanelBoundaries.test_existing_fetch_control_persists_intent_before_dispatch(self)` — [tests/test_panel_boundaries.py:44](desktop_widget/tests/test_panel_boundaries.py#L44)
- `PanelBoundaries.test_keeper_heartbeat_uses_no_writable_catalog(self)` — [tests/test_panel_boundaries.py:67](desktop_widget/tests/test_panel_boundaries.py#L67)
- `PanelSnapshotTest.setUp(self)` — [tests/test_panel_snapshot.py:14](desktop_widget/tests/test_panel_snapshot.py#L14)
- `PanelSnapshotTest.test_default_and_panel_do_not_collect_retired_workflows(self)` — [tests/test_panel_snapshot.py:26](desktop_widget/tests/test_panel_snapshot.py#L26)
- `PanelSnapshotTest.test_manual_marks_and_fetch_receipts_are_read_only(self)` — [tests/test_panel_snapshot.py:43](desktop_widget/tests/test_panel_snapshot.py#L43)
- `PanelSnapshotTest.test_formula_app_health_and_local_work_are_independent(self)` — [tests/test_panel_snapshot.py:69](desktop_widget/tests/test_panel_snapshot.py#L69)
- `PanelSnapshotTest.test_unavailable_fetch_does_not_hide_app_or_enable_a_control(self)` — [tests/test_panel_snapshot.py:97](desktop_widget/tests/test_panel_snapshot.py#L97)

## 文件 SHA-256

```json
{
  "README.md": "144f41bdf291499279ca4eb3ca7893d2bb56a7684042ad2e300c3d06b09fa257",
  "TaskPanel.swift": "71d5aae95dd6354d8f43f73960f0ad851f8c43da48057f8b510dbbf0dfbb9f65",
  "__init__.py": "078975e13a62652e925d3c196677526ca623e526ba3ee1985870ae67e0e2ca8f",
  "api.py": "eec65b732bc369c5216bb8eecc31191b7950850b19f47f8158353ea537d5bd3e",
  "app_windows.py": "6eb94ea12e813e65124480e196720de8f5190150e810afb99bb6c0f328417e0e",
  "control.py": "8dfa631eb584cdf587e0e1f9d8edc3cef0607cb5db1e4c705aecdbda46676794",
  "interface.json": "8ab1a25ccb7cb8164b8b47492df8b83073fa3b1f827d6985e94660a55eac4256",
  "panel_config.py": "19f58a24ab4b2fcb19112b6b079de2b67548f78b2ce0878ebfb5bd969dd7b71a",
  "pyproject.toml": "880bd4217f68e6f86c91e80649deb6594dfdda681363db590ebf04c57956577f",
  "snapshot.py": "876bbf7c93f58bc1f2756127f64030dde7c8a409cc21c7de8d59631a2723e40f",
  "tests/__init__.py": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "tests/test_app_windows.py": "01e31e3afa8387f8f117ed9dcf41cecf567f4123b6db3d660b2e3d2d7307838c",
  "tests/test_panel_boundaries.py": "2813fdba6b6823489f1f8fcc7ec49fcb680cbad28e2bd4f9ef8dd28aa577f427",
  "tests/test_panel_snapshot.py": "b29281d52eb38134e1354dba0b049c194131c6a07668430ba57ccc441fcfa0a4",
  "启动任务面板.command": "839c888467c0842f01bb9baff51e2b5d679dd990b6265d0843e906784fb3a469"
}
```
