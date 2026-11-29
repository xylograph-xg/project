# codex_web_client：自动接口快照

由全局更新生成；仅记录当前源码结构，不承诺业务语义或运行验收。默认参数值以源码/人工工具卡为准。列出的文件级函数也可能是内部实现，不自动成为公共 API。

权威目录：`codex_web_client`

## 相对已审查基线的变化

无源码变化。

## Python 声明

- `main()` — [__main__.py:10](codex_web_client/__main__.py#L10)
- `Client.__init__(self, state_dir=…, *, port=…, timeout=…)` — [api.py:132](codex_web_client/api.py#L132)
- `Client.health(self)` — [api.py:168](codex_web_client/api.py#L168)
- `Client.pro_document_turn(self, prompt, pdf=…)` — [api.py:198](codex_web_client/api.py#L198)
- `Client.document_turn(self, prompt, pdf=…, *, profile=…)` — [api.py:201](codex_web_client/api.py#L201)
- `Client.submit(self, key, prompt, *, workdir=…, require_command=…, expected=…, json_match=…, images=…, guarded=…)` — [api.py:263](codex_web_client/api.py#L263)
- `Client.get(self, key)` — [api.py:304](codex_web_client/api.py#L304)
- `Client.counts(self)` — [api.py:317](codex_web_client/api.py#L317)
- `Client.dispatch_status(self)` — [api.py:321](codex_web_client/api.py#L321)
- `Client.run_once(self, *, before_send=…, key=…, pro_first=…, parallel_slot=…, allow_pro=…)` — [api.py:357](codex_web_client/api.py#L357)
- `ClientTests.setUp(self)` — [tests/test_client.py:13](codex_web_client/tests/test_client.py#L13)
- `ClientTests.evidence(self, text, *, command=…, message=…, completed=…, exited=…)` — [tests/test_client.py:18](codex_web_client/tests/test_client.py#L18)
- `ClientTests.test_finished_without_command(self)` — [tests/test_client.py:35](codex_web_client/tests/test_client.py#L35)
- `ClientTests.test_incomplete(self)` — [tests/test_client.py:40](codex_web_client/tests/test_client.py#L40)
- `ClientTests.test_mixed_answer(self)` — [tests/test_client.py:44](codex_web_client/tests/test_client.py#L44)
- `ClientTests.test_unknown_exit(self)` — [tests/test_client.py:48](codex_web_client/tests/test_client.py#L48)
- `ClientTests.test_recover_and_reuse(self)` — [tests/test_client.py:52](codex_web_client/tests/test_client.py#L52)
- `ClientTests.test_json_accept(self)` — [tests/test_client.py:61](codex_web_client/tests/test_client.py#L61)
- `ClientTests.test_json_reject_wrong_type_or_duplicate(self)` — [tests/test_client.py:65](codex_web_client/tests/test_client.py#L65)
- `ClientTests.test_lock_and_offline(self)` — [tests/test_client.py:71](codex_web_client/tests/test_client.py#L71)
- `ClientTests.test_concurrent_submission(self)` — [tests/test_client.py:81](codex_web_client/tests/test_client.py#L81)
- `ClientTests.fake_cli(self, body)` — [tests/test_client.py:87](codex_web_client/tests/test_client.py#L87)
- `ClientTests.test_timeout_is_not_replayed(self)` — [tests/test_client.py:93](codex_web_client/tests/test_client.py#L93)
- `ClientTests.test_exited_zero_without_events(self)` — [tests/test_client.py:102](codex_web_client/tests/test_client.py#L102)
- `ClientTests.test_backoff_persists_across_workers_and_clears_on_success(self)` — [tests/test_client.py:110](codex_web_client/tests/test_client.py#L110)
- `ClientTests.test_guarded_images_frozen_select_exact_job(self)` — [tests/test_client.py:121](codex_web_client/tests/test_client.py#L121)
- `ClientTests.test_pro_then_extra_high_then_high_with_persistent_quota_evidence(self)` — [tests/test_client.py:135](codex_web_client/tests/test_client.py#L135)
- `ClientTests.test_general_limit_and_uncertain_submission_never_retry_job(self)` — [tests/test_client.py:154](codex_web_client/tests/test_client.py#L154)
- `ClientTests.test_app_upload_quota_blocks_next_dispatch_across_models_and_restart(self)` — [tests/test_client.py:164](codex_web_client/tests/test_client.py#L164)
- `ClientTests.test_five_parallel_keys_keep_exclusive_job_and_slot_locks(self)` — [tests/test_client.py:178](codex_web_client/tests/test_client.py#L178)
- `ClientTests.test_parallel_success_keeps_another_jobs_quota_cooldown(self)` — [tests/test_client.py:207](codex_web_client/tests/test_client.py#L207)
- `ClientTests.test_absent_pro_starts_extra_high_then_high_on_unsent_tier_quota(self)` — [tests/test_client.py:216](codex_web_client/tests/test_client.py#L216)
- `ClientTests.test_inspection_contention_cools_one_slot_and_keeps_failed_job_for_review(self)` — [tests/test_client.py:230](codex_web_client/tests/test_client.py#L230)

## 文件 SHA-256

```json
{
  "README.md": "3fe96d77e80ec488ec63099765812efb22978b0d0d033372261a05717f5cb9a8",
  "__init__.py": "e6a2cd2a4b36d0a21213b66d110e3fd37562efa8d5b36f41ac85db52d982c7a4",
  "__main__.py": "97194f8f36876c9aeb75cc510efe37232f308d92c8f82160e37d7ae11072d3a4",
  "api.py": "aea28dbb2e3131625e9814a7f103eb9c32bfcb3a793713ae30beb63425e44fbb",
  "interface.json": "a65d536c2c3ab7b6f2568459b55428302e3dccc2e39e55d201df351d5b9dbc48",
  "pyproject.toml": "ad41b5014e61f09ea8ba291caac35a20e1e119de7a823fa0735e98b0e377ccd5",
  "setup.cfg": "15d16abb5ba9eb774ec7a80b5825f7e5a717cf417344e7054bf2c8e2178a3890",
  "tests/__init__.py": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "tests/test_client.py": "4b940a535d84e5e2b67714771cf4d51292981f42aeeea7f7a90a8ce173413520"
}
```
