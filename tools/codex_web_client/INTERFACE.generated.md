# codex_web_client：自动接口快照

由全局更新生成；仅记录当前源码结构，不承诺业务语义或运行验收。默认参数值以源码/人工工具卡为准。列出的文件级函数也可能是内部实现，不自动成为公共 API。

权威目录：`codex_web_client`

## 相对已审查基线的变化

无源码变化。

## Python 声明

- `main()` — [__main__.py:10](codex_web_client/__main__.py#L10)
- `Client.__init__(self, state_dir=…, *, port=…, timeout=…)` — [api.py:140](codex_web_client/api.py#L140)
- `Client.health(self)` — [api.py:177](codex_web_client/api.py#L177)
- `Client.pro_document_turn(self, prompt, pdf=…)` — [api.py:207](codex_web_client/api.py#L207)
- `Client.document_turn(self, prompt, pdf=…, *, profile=…)` — [api.py:210](codex_web_client/api.py#L210)
- `Client.submit(self, key, prompt, *, workdir=…, require_command=…, expected=…, json_match=…, images=…, guarded=…)` — [api.py:272](codex_web_client/api.py#L272)
- `Client.get(self, key)` — [api.py:313](codex_web_client/api.py#L313)
- `Client.retry_guarded(self, key, *, updated, rejected_sha256=…)` — [api.py:326](codex_web_client/api.py#L326)
- `Client.counts(self)` — [api.py:369](codex_web_client/api.py#L369)
- `Client.dispatch_status(self)` — [api.py:373](codex_web_client/api.py#L373)
- `Client.run_once(self, *, before_send=…, key=…, pro_first=…, parallel_slot=…, allow_pro=…)` — [api.py:413](codex_web_client/api.py#L413)
- `ClientTests.setUp(self)` — [tests/test_client.py:13](codex_web_client/tests/test_client.py#L13)
- `ClientTests.evidence(self, text, *, command=…, message=…, completed=…, exited=…)` — [tests/test_client.py:18](codex_web_client/tests/test_client.py#L18)
- `ClientTests.test_finished_without_command(self)` — [tests/test_client.py:35](codex_web_client/tests/test_client.py#L35)
- `ClientTests.test_incomplete(self)` — [tests/test_client.py:44](codex_web_client/tests/test_client.py#L44)
- `ClientTests.test_mixed_answer(self)` — [tests/test_client.py:48](codex_web_client/tests/test_client.py#L48)
- `ClientTests.test_unknown_exit(self)` — [tests/test_client.py:52](codex_web_client/tests/test_client.py#L52)
- `ClientTests.test_recover_and_reuse(self)` — [tests/test_client.py:56](codex_web_client/tests/test_client.py#L56)
- `ClientTests.test_json_accept(self)` — [tests/test_client.py:65](codex_web_client/tests/test_client.py#L65)
- `ClientTests.test_json_reject_wrong_type_or_duplicate(self)` — [tests/test_client.py:69](codex_web_client/tests/test_client.py#L69)
- `ClientTests.test_lock_and_offline(self)` — [tests/test_client.py:75](codex_web_client/tests/test_client.py#L75)
- `ClientTests.test_concurrent_submission(self)` — [tests/test_client.py:85](codex_web_client/tests/test_client.py#L85)
- `ClientTests.fake_cli(self, body)` — [tests/test_client.py:91](codex_web_client/tests/test_client.py#L91)
- `ClientTests.test_timeout_is_not_replayed(self)` — [tests/test_client.py:97](codex_web_client/tests/test_client.py#L97)
- `ClientTests.test_exited_zero_without_events(self)` — [tests/test_client.py:106](codex_web_client/tests/test_client.py#L106)
- `ClientTests.test_backoff_persists_across_workers_and_clears_on_success(self)` — [tests/test_client.py:114](codex_web_client/tests/test_client.py#L114)
- `ClientTests.test_guarded_images_frozen_select_exact_job(self)` — [tests/test_client.py:125](codex_web_client/tests/test_client.py#L125)
- `ClientTests.test_pro_then_extra_high_then_high_with_persistent_quota_evidence(self)` — [tests/test_client.py:139](codex_web_client/tests/test_client.py#L139)
- `ClientTests.test_conversation_limit_persists_and_retries_after_half_hour(self)` — [tests/test_client.py:158](codex_web_client/tests/test_client.py#L158)
- `ClientTests.test_general_limit_and_uncertain_submission_never_retry_job(self)` — [tests/test_client.py:171](codex_web_client/tests/test_client.py#L171)
- `ClientTests.test_app_upload_quota_blocks_next_dispatch_across_models_and_restart(self)` — [tests/test_client.py:181](codex_web_client/tests/test_client.py#L181)
- `ClientTests.test_five_parallel_keys_keep_exclusive_job_and_slot_locks(self)` — [tests/test_client.py:195](codex_web_client/tests/test_client.py#L195)
- `ClientTests.test_parallel_success_keeps_another_jobs_quota_cooldown(self)` — [tests/test_client.py:224](codex_web_client/tests/test_client.py#L224)
- `ClientTests.test_absent_pro_starts_extra_high_then_high_on_unsent_tier_quota(self)` — [tests/test_client.py:233](codex_web_client/tests/test_client.py#L233)
- `ClientTests.test_inspection_contention_cools_one_slot_and_keeps_failed_job_for_review(self)` — [tests/test_client.py:247](codex_web_client/tests/test_client.py#L247)
- `ClientTests.test_retry_preserves_attempt_and_rechecks_command(self)` — [tests/test_client.py:273](codex_web_client/tests/test_client.py#L273)

## 文件 SHA-256

```json
{
  "README.md": "0605cd2c8a4f364bb648a1d535ae1f69e1b5c98955fb7859a72674d442736635",
  "__init__.py": "e6a2cd2a4b36d0a21213b66d110e3fd37562efa8d5b36f41ac85db52d982c7a4",
  "__main__.py": "97194f8f36876c9aeb75cc510efe37232f308d92c8f82160e37d7ae11072d3a4",
  "api.py": "85d9ce3493d7177a11043118f1bb43d77956f57d00f195f8e5ead44b994c4d97",
  "interface.json": "5860f1f16ddb82a146b1badbd108d13eaede86d14b200299b62d46898211c3be",
  "pyproject.toml": "ad41b5014e61f09ea8ba291caac35a20e1e119de7a823fa0735e98b0e377ccd5",
  "setup.cfg": "15d16abb5ba9eb774ec7a80b5825f7e5a717cf417344e7054bf2c8e2178a3890",
  "tests/__init__.py": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "tests/test_client.py": "2fe9fcfcaa2d3c94464e1df322f9400a7ce4079e97d92f7e3e5fc28b66952888"
}
```
