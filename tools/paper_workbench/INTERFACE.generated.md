# paper_workbench：自动接口快照

由全局更新生成；仅记录当前源码结构，不承诺业务语义或运行验收。默认参数值以源码/人工工具卡为准。列出的文件级函数也可能是内部实现，不自动成为公共 API。

权威目录：`.`

## 相对已审查基线的变化

无源码变化。

## Python 声明

- `match_pdf(path, papers)` — [reading/batch_import.py:7](reading/batch_import.py#L7)
- `supplement_key(path)` — [reading/library_index.py:20](reading/library_index.py#L20)
- `is_reading_asset(path, root)` — [reading/library_index.py:32](reading/library_index.py#L32)
- `versioned_url(url, path)` — [reading/library_index.py:40](reading/library_index.py#L40)
- `rebuild(folder, items=…, *, jobs=…)` — [reading/library_index.py:45](reading/library_index.py#L45)
- `page(catalog, *, tab=…, query=…, limit=…, offset=…, channel=…)` — [reading/library_page.py:6](reading/library_page.py#L6)
- `OperationalHandler.handleError(self, record)` — [reading/log_output.py:9](reading/log_output.py#L9)
- `LogStream.__init__(self, handler)` — [reading/log_output.py:15](reading/log_output.py#L15)
- `LogStream.write(self, text)` — [reading/log_output.py:16](reading/log_output.py#L16)
- `LogStream.flush(self)` — [reading/log_output.py:21](reading/log_output.py#L21)
- `LogStream.isatty(self)` — [reading/log_output.py:22](reading/log_output.py#L22)
- `run_logged()` — [reading/log_output.py:25](reading/log_output.py#L25)
- `spawn_logged(args, path, **kwargs)` — [reading/log_output.py:40](reading/log_output.py#L40)
- `install(catalog)` — [reading/manual_literature.py:16](reading/manual_literature.py#L16)
- `inspect_file(path)` — [reading/manual_literature.py:71](reading/manual_literature.py#L71)
- `import_selected_pdf(catalog, config, path)` — [reading/manual_literature.py:288](reading/manual_literature.py#L288)
- `run_once(catalog, config)` — [reading/manual_literature.py:294](reading/manual_literature.py#L294)
- `install(catalog)` — [reading/reading_library.py:10](reading/reading_library.py#L10)
- `ensure_installed(catalog)` — [reading/reading_library.py:25](reading/reading_library.py#L25)
- `reading(catalog, pid)` — [reading/reading_library.py:33](reading/reading_library.py#L33)
- `update(catalog, pid, patch)` — [reading/reading_library.py:42](reading/reading_library.py#L42)
- `digest(path)` — [reading/storage.py:7](reading/storage.py#L7)
- `move_verified(source, library, expected, guard)` — [reading/storage.py:11](reading/storage.py#L11)
- `BatchMatchingTests.setUp(self)` — [reading/tests/test_batch_import.py:7](reading/tests/test_batch_import.py#L7)
- `BatchMatchingTests.match(self, text)` — [reading/tests/test_batch_import.py:11](reading/tests/test_batch_import.py#L11)
- `BatchMatchingTests.test_exact_identity(self)` — [reading/tests/test_batch_import.py:15](reading/tests/test_batch_import.py#L15)
- `BatchMatchingTests.test_doi_in_reference_without_title_needs_confirmation(self)` — [reading/tests/test_batch_import.py:18](reading/tests/test_batch_import.py#L18)
- `BatchMatchingTests.test_multiple_known_dois_needs_confirmation(self)` — [reading/tests/test_batch_import.py:21](reading/tests/test_batch_import.py#L21)
- `BatchMatchingTests.test_unique_title_without_doi(self)` — [reading/tests/test_batch_import.py:24](reading/tests/test_batch_import.py#L24)
- `BatchMatchingTests.test_unknown_document(self)` — [reading/tests/test_batch_import.py:27](reading/tests/test_batch_import.py#L27)
- `pdf_bytes(title, doi)` — [reading/tests/test_manual_intake.py:21](reading/tests/test_manual_intake.py#L21)
- `ManualIntake.setUp(self)` — [reading/tests/test_manual_intake.py:32](reading/tests/test_manual_intake.py#L32)
- `ManualIntake.server(self)` — [reading/tests/test_manual_intake.py:49](reading/tests/test_manual_intake.py#L49)
- `ManualIntake.test_upload_restart_legacy_marks_and_retired_routes(self)` — [reading/tests/test_manual_intake.py:71](reading/tests/test_manual_intake.py#L71)
- `ManualIntake.test_scan_launcher_and_index_keep_seed_and_ordinary_intake_separate(self)` — [reading/tests/test_manual_intake.py:106](reading/tests/test_manual_intake.py#L106)
- `setup(config, local_port)` — [workbench/tailscale_access.py:8](workbench/tailscale_access.py#L8)
- `CsvAudit.test_formula_prefixes(self)` — [workbench/tests/test_audit_regressions.py:13](workbench/tests/test_audit_regressions.py#L13)
- `UploadAudit.test_expiration_preserves_queued_input_and_quota(self)` — [workbench/tests/test_audit_regressions.py:18](workbench/tests/test_audit_regressions.py#L18)
- `SlowConnectionAudit.test_sixteen_incomplete_headers_do_not_starve_health(self)` — [workbench/tests/test_audit_regressions.py:36](workbench/tests/test_audit_regressions.py#L36)
- `LogAudit.test_live_child_rotates_without_restart(self)` — [workbench/tests/test_audit_regressions.py:42](workbench/tests/test_audit_regressions.py#L42)
- `TailscaleServe.probe(self, serve_config)` — [workbench/tests/test_tailscale.py:11](workbench/tests/test_tailscale.py#L11)
- `TailscaleServe.test_private_route_targets_loopback_and_reuses_matching_proxy(self)` — [workbench/tests/test_tailscale.py:23](workbench/tests/test_tailscale.py#L23)
- `TailscaleServe.test_funnel_and_occupied_port_preserve_local_only_access(self)` — [workbench/tests/test_tailscale.py:30](workbench/tests/test_tailscale.py#L30)
- `WorkbenchAccess.test_reveal_local_uses_catalog_path_and_rejects_arbitrary_paths(self)` — [workbench/tests/test_workbench_access.py:18](workbench/tests/test_workbench_access.py#L18)
- `WorkbenchAccess.test_original_can_use_only_a_hash_matching_legacy_copy(self)` — [workbench/tests/test_workbench_access.py:30](workbench/tests/test_workbench_access.py#L30)
- `WorkbenchAccess.test_unchanged_state_returns_304_and_modified_state_invalidates_etag(self)` — [workbench/tests/test_workbench_access.py:42](workbench/tests/test_workbench_access.py#L42)
- `WorkbenchAccess.setUp(self)` — [workbench/tests/test_workbench_access.py:48](workbench/tests/test_workbench_access.py#L48)
- `WorkbenchAccess.tearDown(self)` — [workbench/tests/test_workbench_access.py:60](workbench/tests/test_workbench_access.py#L60)
- `WorkbenchAccess.request(self, path, body=…, headers=…)` — [workbench/tests/test_workbench_access.py:62](workbench/tests/test_workbench_access.py#L62)
- `WorkbenchAccess.test_public_bootstrap_never_discloses_token_or_catalog_and_sets_csp(self)` — [workbench/tests/test_workbench_access.py:67](workbench/tests/test_workbench_access.py#L67)
- `WorkbenchAccess.test_all_data_gets_require_authentication(self)` — [workbench/tests/test_workbench_access.py:72](workbench/tests/test_workbench_access.py#L72)
- `WorkbenchAccess.test_session_cookie_allows_pdf_and_state_without_exposing_post_token(self)` — [workbench/tests/test_workbench_access.py:77](workbench/tests/test_workbench_access.py#L77)
- `WorkbenchAccess.test_cross_origin_post_rejected_even_with_token(self)` — [workbench/tests/test_workbench_access.py:85](workbench/tests/test_workbench_access.py#L85)
- `WorkbenchAccess.test_passwordless_loopback_and_tailnet_reads_and_same_origin_writes(self)` — [workbench/tests/test_workbench_access.py:90](workbench/tests/test_workbench_access.py#L90)
- `WorkbenchAccess.available_slots(semaphore)` — [workbench/tests/test_workbench_access.py:123](workbench/tests/test_workbench_access.py#L123)
- `WorkbenchAccess.assert_request_capacity_released(self, timeout=…)` — [workbench/tests/test_workbench_access.py:127](workbench/tests/test_workbench_access.py#L127)
- `WorkbenchAccess.admitted_idle_connections(self, prefix=…)` — [workbench/tests/test_workbench_access.py:136](workbench/tests/test_workbench_access.py#L136)
- `WorkbenchAccess.test_slow_connections_are_bounded_and_release_capacity_on_close(self)` — [workbench/tests/test_workbench_access.py:169](workbench/tests/test_workbench_access.py#L169)
- `WorkbenchAccess.test_complete_requests_are_bounded_and_release_capacity(self)` — [workbench/tests/test_workbench_access.py:176](workbench/tests/test_workbench_access.py#L176)
- `WorkbenchAccess.test_capacity_check_rejects_permanent_slot_loss(self)` — [workbench/tests/test_workbench_access.py:208](workbench/tests/test_workbench_access.py#L208)
- `WorkbenchAccess.test_health_requires_authentication_and_reports_only_the_web_service(self)` — [workbench/tests/test_workbench_access.py:216](workbench/tests/test_workbench_access.py#L216)
- `WorkbenchAccess.test_reading_api_is_authenticated_preserves_notes_and_invalidates_state_etag(self)` — [workbench/tests/test_workbench_access.py:224](workbench/tests/test_workbench_access.py#L224)
- `WorkbenchService.setUp(self)` — [workbench/tests/test_workbench_service.py:21](workbench/tests/test_workbench_service.py#L21)
- `WorkbenchService.tearDown(self)` — [workbench/tests/test_workbench_service.py:30](workbench/tests/test_workbench_service.py#L30)
- `WorkbenchService.command(self)` — [workbench/tests/test_workbench_service.py:41](workbench/tests/test_workbench_service.py#L41)
- `WorkbenchService.health(self, token)` — [workbench/tests/test_workbench_service.py:43](workbench/tests/test_workbench_service.py#L43)
- `WorkbenchService.test_callers_exit_and_one_background_server_survives_with_no_jobs_or_control_changes(self)` — [workbench/tests/test_workbench_service.py:46](workbench/tests/test_workbench_service.py#L46)
- `WorkbenchService.test_unreadable_access_record_blocks_launch_and_remains_unchanged(self)` — [workbench/tests/test_workbench_service.py:68](workbench/tests/test_workbench_service.py#L68)
- `WorkbenchService.test_explicit_restart_preserves_the_existing_remote_access_token(self)` — [workbench/tests/test_workbench_service.py:74](workbench/tests/test_workbench_service.py#L74)
- `upload_lock(catalog)` — [workbench/upload_storage.py:12](workbench/upload_storage.py#L12)
- `collect(catalog, *, apply=…, ttl_seconds=…)` — [workbench/upload_storage.py:17](workbench/upload_storage.py#L17)
- `write_upload(folder, body)` — [workbench/upload_storage.py:45](workbench/upload_storage.py#L45)
- `prepare(catalog, config, incoming)` — [workbench/upload_storage.py:55](workbench/upload_storage.py#L55)
- `csv_text(value)` — [workbench/web.py:32](workbench/web.py#L32)
- `original_path(catalog, paper)` — [workbench/web.py:37](workbench/web.py#L37)
- `WorkbenchHTTPServer.__init__(self, *args, **kwargs)` — [workbench/web.py:63](workbench/web.py#L63)
- `WorkbenchHTTPServer.process_request(self, request, address)` — [workbench/web.py:68](workbench/web.py#L68)
- `WorkbenchHTTPServer.process_request_thread(self, *args)` — [workbench/web.py:102](workbench/web.py#L102)
- `serve(config, config_path, port, open_browser, *, background=…, access_token=…)` — [workbench/web.py:107](workbench/web.py#L107)
- `create_http_server(config, catalog, port, token, allowed_hosts, allowed_origins)` — [workbench/web.py:147](workbench/web.py#L147)
- `access(config, port)` — [workbench/workbench_service.py:20](workbench/workbench_service.py#L20)
- `probe(config, port)` — [workbench/workbench_service.py:32](workbench/workbench_service.py#L32)
- `announce(record, port, open_browser)` — [workbench/workbench_service.py:53](workbench/workbench_service.py#L53)
- `start(config, port=…, open_browser=…, timeout=…)` — [workbench/workbench_service.py:63](workbench/workbench_service.py#L63)
- `run(config, port)` — [workbench/workbench_service.py:87](workbench/workbench_service.py#L87)
- `main()` — [workbench/workbench_service.py:100](workbench/workbench_service.py#L100)

## 文件 SHA-256

```json
{
  "README.md": "d9a5c487e5cbb0bd6dda9ee96107e5c369d8d77bfafeac7cf4093e24084869cb",
  "reading/README.md": "d47967c209b779f09289cf4fd6cb3dba724b039364892c22a7652a9d30ffffe9",
  "reading/__init__.py": "660f469dc0b0e26ec14bd132f69b9cb2d19e0cc35d6a0b83f380ddeb2979e72b",
  "reading/api.py": "47b873bd46e0ff58f3c8db5a662df88f0216335e1caee3fbae44858a1a2927b6",
  "reading/batch_import.py": "8b02073098a0c40e029d51ef0f9a07b04268e2105be6af886bf1101209868c62",
  "reading/interface.json": "5316e87838c87313e0f66e5c02d5e90d7a01496a9efb4bbf7d2f13e008315e20",
  "reading/library_index.py": "8d8607f9d248f4c6a782e7478780e192b940a078d08b4dd678bb7a3a1f9cc4d8",
  "reading/library_page.py": "54f96c8a9bb411946decb95c57adb5e3e9ec5d5384e450fa73717ba18cfc3b22",
  "reading/log_output.py": "bd91adc293e817d58e964115b28c747dbe4d36ad3fb132e33d2ab13153c81728",
  "reading/manual_literature.py": "5dadba6eec4af06c5bad53387b093156ccd80b094e5edae021802d05ad68e18f",
  "reading/pyproject.toml": "359ebf900916e4ec71f556c590d3a1630c81ff3a67ea00f350338ed4ef5061d6",
  "reading/reading_library.py": "f692f6d1352ccd28dc66d2ca0f008de0debbeb0e33457f7b864ab2c58a54de6d",
  "reading/storage.py": "d934e84e0e08a2d52bf0ff21c0e4ce6afc85d2475680ea3b8eb6aae0abc131ee",
  "reading/tests/__init__.py": "3a55b3b4ff49b9f5657fa82ffe6a56c461a5728ce78a7910c0d29834c6b91cf0",
  "reading/tests/test_batch_import.py": "8143c619b4d67a3c618cb5bbbfa4acbee719c56cf82d46567dcb99c7dfa0e00b",
  "reading/tests/test_manual_intake.py": "14e528da54d0fb5e70eb65b7bed29ea3124b47aa61c5e6c8d1994601587b82ac",
  "workbench/README.md": "b2a6d8d2c931fcf3d0ceef8faa9f84725241c1e39e4395e1b0dd0fef0290ab5b",
  "workbench/__init__.py": "2a704838b856500571c6252da877c2d384019dcef54b0c23c7df087fa47942a7",
  "workbench/api.py": "47b873bd46e0ff58f3c8db5a662df88f0216335e1caee3fbae44858a1a2927b6",
  "workbench/interface.json": "5275a2bc8f91dead7ca687f5ea2e1147ad914b0eddf602246dbd98a1d69ad0cd",
  "workbench/pyproject.toml": "f58122ac30fd5dce509f87280da8d3131250da9c0e319726e9d3578dbc85f31c",
  "workbench/reader.js": "e253de352fb2ae3b6b971291ef7951452087ff0f159cc926fe9cde9baf29d9b9",
  "workbench/tailscale_access.py": "fe48471a415b3729a0f5081b20d9b2b26c5dbd19917dddbb321a06c1819b57c5",
  "workbench/tests/__init__.py": "3a55b3b4ff49b9f5657fa82ffe6a56c461a5728ce78a7910c0d29834c6b91cf0",
  "workbench/tests/test_audit_regressions.py": "6262c4c82c93405e5ac2b96433feda6ed8a0885dd8b2503f2f68468720058b9d",
  "workbench/tests/test_tailscale.py": "31fccc070f0bbf5d02eaa8ec6de2bfbb498212b4be69dd4c2b08f022986ae8ca",
  "workbench/tests/test_workbench_access.py": "a5de1bcd617eec59d969837874e08229d9167738ac6c97c9126592f2933655b2",
  "workbench/tests/test_workbench_service.py": "da6ac5858e388093108ba61b45625399580795e1d0728a76341440c676d48164",
  "workbench/upload_storage.py": "95193c663899855ac62789b729cc8ab441b2bf4057944b4d386fc2f515a1a2de",
  "workbench/web.py": "6cfe7e1613e5d25ccc68b6b8b6700134bf0938b329280cb310cd053ed5c424c7",
  "workbench/workbench.html": "09817b07f08e7883488c631202a9a0a87301d3d5867ba7420eb85615bd60eb61",
  "workbench/workbench_service.py": "efd24e57b1a825ca7c8d17f364d9b90b2f91abf5f1b9d40848593f11dd975a1a"
}
```
