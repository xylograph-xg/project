# oled_formulas：自动接口快照

由全局更新生成；仅记录当前源码结构，不承诺业务语义或运行验收。默认参数值以源码/人工工具卡为准。列出的文件级函数也可能是内部实现，不自动成为公共 API。

权威目录：`oled_formulas`

## 相对已审查基线的变化

无源码变化。

## Python 声明

- `load_config(path)` — [__main__.py:15](oled_formulas/__main__.py#L15)
- `main()` — [__main__.py:23](oled_formulas/__main__.py#L23)
- `desktop_queue_directory(material_folder)` — [api.py:11](oled_formulas/api.py#L11)
- `archived_unsent(db, output, batch, control, traces)` — [app_queue.py:27](oled_formulas/app_queue.py#L27)
- `admit(db, output, *, control=…, traces=…)` — [app_queue.py:55](oled_formulas/app_queue.py#L55)
- `material(config, root, folder, batch, db, *, answer_format=…)` — [app_queue.py:77](oled_formulas/app_queue.py#L77)
- `AccountCheck.__init__(self)` — [app_queue.py:117](oled_formulas/app_queue.py#L117)
- `AccountCheck.invalidate(self)` — [app_queue.py:123](oled_formulas/app_queue.py#L123)
- `AccountCheck.verify(self, client)` — [app_queue.py:127](oled_formulas/app_queue.py#L127)
- `AccountCheck.completed(self, token, receipt)` — [app_queue.py:158](oled_formulas/app_queue.py#L158)
- `gate()` — [app_queue.py:168](oled_formulas/app_queue.py#L168)
- `sources_ok(config, root, rows)` — [app_queue.py:196](oled_formulas/app_queue.py#L196)
- `set_state(db, batch, state, reason=…)` — [app_queue.py:204](oled_formulas/app_queue.py#L204)
- `prepare_job(client, db, config, root, folder, batch, *, ticket=…)` — [app_queue.py:209](oled_formulas/app_queue.py#L209)
- `dispatch_job(client, config, root, output, batch, active, slot, guard)` — [app_queue.py:238](oled_formulas/app_queue.py#L238)
- `collect_job(db, control, root, output, batch, receipt)` — [app_queue.py:276](oled_formulas/app_queue.py#L276)
- `run(config, control, db, output, active)` — [app_queue.py:301](oled_formulas/app_queue.py#L301)
- `plan(db, root, seeds)` — [display_equations.py:32](oled_formulas/display_equations.py#L32)
- `evidence(page)` — [display_equations.py:49](oled_formulas/display_equations.py#L49)
- `build_packet(db, config, root, folder, batch)` — [display_equations.py:69](oled_formulas/display_equations.py#L69)
- `prose(text)` — [display_equations.py:131](oled_formulas/display_equations.py#L131)
- `mark_page_conflicts(records)` — [display_equations.py:138](oled_formulas/display_equations.py#L138)
- `locate(item, lines)` — [display_equations.py:149](oled_formulas/display_equations.py#L149)
- `transcription_check(item, lines)` — [display_equations.py:226](oled_formulas/display_equations.py#L226)
- `include_edge_symbols(image, box)` — [display_equations.py:249](oled_formulas/display_equations.py#L249)
- `crop_results(folder, manifest, records)` — [display_equations.py:273](oled_formulas/display_equations.py#L273)
- `digest(path)` — [formula_only.py:10](oled_formulas/formula_only.py#L10)
- `app_route(request)` — [formula_only.py:13](oled_formulas/formula_only.py#L13)
- `enabled(config)` — [formula_only.py:19](oled_formulas/formula_only.py#L19)
- `check_answer(raw, job, evidence)` — [formula_only.py:39](oled_formulas/formula_only.py#L39)
- `fresh(config, article, *, for_upload=…)` — [formula_only.py:59](oled_formulas/formula_only.py#L59)
- `publish(db, job, article, receipt, raw)` — [formula_only.py:72](oled_formulas/formula_only.py#L72)
- `run(config)` — [formula_only.py:80](oled_formulas/formula_only.py#L80)
- `control_pilot(config, start)` — [formula_only.py:85](oled_formulas/formula_only.py#L85)
- `replace_text(path, value)` — [formula_pilot.py:8](oled_formulas/formula_pilot.py#L8)
- `image_warning(health)` — [formula_pilot.py:21](oled_formulas/formula_pilot.py#L21)
- `response_objects(raw)` — [formula_pilot.py:25](oled_formulas/formula_pilot.py#L25)
- `save_formulas(control, folder, rec, note)` — [formula_pilot.py:50](oled_formulas/formula_pilot.py#L50)
- `schedule(db, root, control, config)` — [formula_queue.py:20](oled_formulas/formula_queue.py#L20)
- `packet(db, config, root, folder, batch)` — [formula_queue.py:75](oled_formulas/formula_queue.py#L75)
- `publish(db, root, output, batch, folder)` — [formula_queue.py:120](oled_formulas/formula_queue.py#L120)
- `render_paper(db, root, output, paper, cache)` — [formula_queue.py:156](oled_formulas/formula_queue.py#L156)
- `recover_saved_reviews(db, config, control, root, output, active)` — [formula_queue.py:225](oled_formulas/formula_queue.py#L225)
- `refresh_image_reviews(db, root, output, active)` — [formula_queue.py:279](oled_formulas/formula_queue.py#L279)
- `recover_publications(db, root, output, active)` — [formula_queue.py:302](oled_formulas/formula_queue.py#L302)
- `run(config, control, *, stopping=…)` — [formula_queue.py:315](oled_formulas/formula_queue.py#L315)
- `index_paper_order(db)` — [formula_queue.py:345](oled_formulas/formula_queue.py#L345)
- `scalar_node(node)` — [formula_results.py:22](oled_formulas/formula_results.py#L22)
- `check_python(item)` — [formula_results.py:54](oled_formulas/formula_results.py#L54)
- `bound_warning(folder, batch)` — [formula_results.py:70](oled_formulas/formula_results.py#L70)
- `apply_audit_holds(article, source, items)` — [formula_results.py:82](oled_formulas/formula_results.py#L82)
- `python_mapping_issues(item)` — [formula_results.py:94](oled_formulas/formula_results.py#L94)
- `review_python(item)` — [formula_results.py:111](oled_formulas/formula_results.py#L111)
- `verified_latex(article, formulas, review, evidence)` — [formula_results.py:121](oled_formulas/formula_results.py#L121)
- `training_view(article, formulas, review=…, evidence=…)` — [formula_results.py:149](oled_formulas/formula_results.py#L149)
- `frozen_pages(db, folder, batch)` — [formula_results.py:166](oled_formulas/formula_results.py#L166)
- `coverage(db, paper, records)` — [formula_results.py:187](oled_formulas/formula_results.py#L187)
- `release_path(folder)` — [legacy_receipts.py:6](oled_formulas/legacy_receipts.py#L6)
- `EntryTraces.__init__(self, path)` — [legacy_receipts.py:15](oled_formulas/legacy_receipts.py#L15)
- `EntryTraces.refresh(self)` — [legacy_receipts.py:21](oled_formulas/legacy_receipts.py#L21)
- `EntryTraces.verified(self, attempt, status)` — [legacy_receipts.py:43](oled_formulas/legacy_receipts.py#L43)
- `empty_formula_home(check)` — [legacy_receipts.py:60](oled_formulas/legacy_receipts.py#L60)
- `historical_slot_receipt(control, output, batch, state, tid, receipt, original_release=…)` — [legacy_receipts.py:68](oled_formulas/legacy_receipts.py#L68)
- `client_directory(output)` — [owner.py:24](oled_formulas/owner.py#L24)
- `binding(request)` — [owner.py:29](oled_formulas/owner.py#L29)
- `check_original_queue(identity)` — [owner.py:44](oled_formulas/owner.py#L44)
- `eligible(base, request)` — [owner.py:55](oled_formulas/owner.py#L55)
- `exclusive(path, *, existing=…)` — [owner.py:62](oled_formulas/owner.py#L62)
- `drained_client(request)` — [owner.py:72](oled_formulas/owner.py#L72)
- `check_app_drained(config)` — [owner.py:90](oled_formulas/owner.py#L90)
- `check_legacy_drained(config)` — [owner.py:99](oled_formulas/owner.py#L99)
- `verify_legacy_unloaded()` — [owner.py:109](oled_formulas/owner.py#L109)
- `change(config, action)` — [owner.py:121](oled_formulas/owner.py#L121)
- `live_pid(base)` — [owner.py:183](oled_formulas/owner.py#L183)
- `status(config)` — [owner.py:197](oled_formulas/owner.py#L197)
- `serve(config, stopping=…)` — [owner.py:220](oled_formulas/owner.py#L220)
- `read_menu(folder, since, now)` — [pro_menu.py:12](oled_formulas/pro_menu.py#L12)
- `ProMenu.__init__(self, path, diagnostics)` — [pro_menu.py:45](oled_formulas/pro_menu.py#L45)
- `ProMenu.observe(self, now)` — [pro_menu.py:55](oled_formulas/pro_menu.py#L55)
- `ProMenu.retire_slot(self, slot, job)` — [pro_menu.py:82](oled_formulas/pro_menu.py#L82)
- `init(db)` — [retry_queue.py:9](oled_formulas/retry_queue.py#L9)
- `enqueue(db, output, traces, *, batch=…)` — [retry_queue.py:18](oled_formulas/retry_queue.py#L18)
- `check(db, output, folder, n, state, reason, traces)` — [retry_queue.py:42](oled_formulas/retry_queue.py#L42)
- `candidates(db, limit)` — [retry_queue.py:106](oled_formulas/retry_queue.py#L106)
- `reopen(client, db, folder, batch, ticket)` — [retry_queue.py:116](oled_formulas/retry_queue.py#L116)
- `oled_candidate(title, abstract)` — [scope.py:8](oled_formulas/scope.py#L8)
- `ordinary_words_only(record)` — [scope.py:19](oled_formulas/scope.py#L19)
- `AppQueueTests.test_only_clean_unsent_batches_move_and_restart_is_idempotent(self)` — [tests/test_app_queue.py:13](oled_formulas/tests/test_app_queue.py#L13)
- `AppQueueTests.test_account_check_requires_authenticated_embedded_app(self)` — [tests/test_app_queue.py:31](oled_formulas/tests/test_app_queue.py#L31)
- `AppQueueTests.test_no_slot_recovery_requires_absence_of_any_transfer(self)` — [tests/test_app_queue.py:55](oled_formulas/tests/test_app_queue.py#L55)
- `AppQueueTests.test_app_only_route_finishes_without_revisiting_legacy_chrome(self)` — [tests/test_app_queue.py:74](oled_formulas/tests/test_app_queue.py#L74)
- `AppQueueTests.test_free_slot_refills_while_four_other_jobs_are_still_running(self)` — [tests/test_app_queue.py:100](oled_formulas/tests/test_app_queue.py#L100)
- `AppQueueTests.test_pause_collects_inflight_receipt_and_leaves_next_batch_prepared(self)` — [tests/test_app_queue.py:131](oled_formulas/tests/test_app_queue.py#L131)
- `AppQueueTests.test_prepared_batch_can_use_other_slot_while_first_slot_cools(self)` — [tests/test_app_queue.py:151](oled_formulas/tests/test_app_queue.py#L151)
- `AppQueueTests.test_busy_inspector_needs_recent_same_session_evidence(self)` — [tests/test_app_queue.py:173](oled_formulas/tests/test_app_queue.py#L173)
- `DisplayEquations.test_number_is_optional_and_math_inside_a_sentence_is_rejected(self)` — [tests/test_display_equations.py:13](oled_formulas/tests/test_display_equations.py#L13)
- `DisplayEquations.test_no_files_for_inline_or_empty_regions(self)` — [tests/test_display_equations.py:25](oled_formulas/tests/test_display_equations.py#L25)
- `DisplayEquations.test_missing_layout_requires_isolated_math_evidence(self)` — [tests/test_display_equations.py:42](oled_formulas/tests/test_display_equations.py#L42)
- `DisplayEquations.test_oled_scope_and_unfrozen_mixed_batch(self)` — [tests/test_display_equations.py:54](oled_formulas/tests/test_display_equations.py#L54)
- `FormulaTests.test_paper_order_keeps_later_pages_of_earlier_group(self)` — [tests/test_formula_only.py:10](oled_formulas/tests/test_formula_only.py#L10)
- `FormulaTests.test_jsonl_language_label_is_only_removed_before_a_valid_object(self)` — [tests/test_formula_only.py:31](oled_formulas/tests/test_formula_only.py#L31)
- `FormulaTests.test_adjacent_json_objects_preserve_math_and_reject_partial_replies(self)` — [tests/test_formula_only.py:38](oled_formulas/tests/test_formula_only.py#L38)
- `FormulaTests.test_pdf_small_type_qualifier_flags_missing_token(self)` — [tests/test_formula_only.py:47](oled_formulas/tests/test_formula_only.py#L47)
- `FormulaTests.test_vector_symbol_at_left_edge_is_kept_without_crossing_whitespace(self)` — [tests/test_formula_only.py:55](oled_formulas/tests/test_formula_only.py#L55)
- `FormulaTests.test_mode_requires_all_original_pauses(self)` — [tests/test_formula_only.py:66](oled_formulas/tests/test_formula_only.py#L66)
- `FormulaTests.test_packet_coverage(self)` — [tests/test_formula_only.py:77](oled_formulas/tests/test_formula_only.py#L77)
- `FormulaTests.test_multi_paper_batch_preserves_multiple_equations_and_non_equations(self)` — [tests/test_formula_only.py:89](oled_formulas/tests/test_formula_only.py#L89)
- `OwnerTests.setUp(self)` — [tests/test_owner.py:23](oled_formulas/tests/test_owner.py#L23)
- `OwnerTests.change(self, action)` — [tests/test_owner.py:56](oled_formulas/tests/test_owner.py#L56)
- `OwnerTests.adopt(self)` — [tests/test_owner.py:59](oled_formulas/tests/test_owner.py#L59)
- `OwnerTests.cli(self, action)` — [tests/test_owner.py:64](oled_formulas/tests/test_owner.py#L64)
- `OwnerTests.test_pause_handoff_double_start_fence_and_rollback(self)` — [tests/test_owner.py:67](oled_formulas/tests/test_owner.py#L67)
- `OwnerTests.test_manual_start_releases_one_idle_probe_and_wakes_owner(self)` — [tests/test_owner.py:97](oled_formulas/tests/test_owner.py#L97)
- `OwnerTests.test_orphaned_app_worker_blocks_both_handoffs(self)` — [tests/test_owner.py:114](oled_formulas/tests/test_owner.py#L114)
- `OwnerTests.test_disabled_and_bootout_are_both_required(self)` — [tests/test_owner.py:129](oled_formulas/tests/test_owner.py#L129)
- `OwnerTests.test_changed_pauses_or_receipt_database_fail_closed(self)` — [tests/test_owner.py:141](oled_formulas/tests/test_owner.py#L141)
- `OwnerTests.test_real_service_and_cli_resume_sending_into_review_without_resend(self)` — [tests/test_owner.py:160](oled_formulas/tests/test_owner.py#L160)
- `OwnerTests.test_pause_drains_under_exclusive_lease(self)` — [tests/test_owner.py:202](oled_formulas/tests/test_owner.py#L202)
- `OwnerTests.test_unbound_or_missing_traces_cannot_admit_an_old_batch(self)` — [tests/test_owner.py:239](oled_formulas/tests/test_owner.py#L239)
- `OwnerTests.test_orphaned_client_request_cannot_create_a_new_batch_key(self)` — [tests/test_owner.py:250](oled_formulas/tests/test_owner.py#L250)
- `ProMenuTests.test_single_window_cadence_across_restart_and_preservation(self)` — [tests/test_pro_menu.py:12](oled_formulas/tests/test_pro_menu.py#L12)
- `ProjectEntry.test_owner_status_is_public_and_card_hook_cannot_dispatch(self)` — [tests/test_project_entry.py:7](oled_formulas/tests/test_project_entry.py#L7)
- `ReportRegressions.test_training_candidates_and_printed_labels(self)` — [tests/test_report_regressions.py:15](oled_formulas/tests/test_report_regressions.py#L15)
- `ReportRegressions.test_scientific_training_receipt_is_bound_to_saved_formula(self)` — [tests/test_report_regressions.py:32](oled_formulas/tests/test_report_regressions.py#L32)
- `ReportRegressions.test_code_is_validated_without_execution(self)` — [tests/test_report_regressions.py:51](oled_formulas/tests/test_report_regressions.py#L51)
- `ReportRegressions.test_publish_recovery_and_partial_coverage(self)` — [tests/test_report_regressions.py:63](oled_formulas/tests/test_report_regressions.py#L63)
- `ReportRegressions.test_disjoint_box_requires_unique_printed_equation_number(self)` — [tests/test_report_regressions.py:135](oled_formulas/tests/test_report_regressions.py#L135)
- `RetryTests.setUp(self)` — [tests/test_retry_queue.py:14](oled_formulas/tests/test_retry_queue.py#L14)
- `RetryTests.test_rotate_after_failure_restart_and_delay(self)` — [tests/test_retry_queue.py:38](oled_formulas/tests/test_retry_queue.py#L38)
- `RetryTests.test_same_key_recovery_and_terminal_proof(self)` — [tests/test_retry_queue.py:50](oled_formulas/tests/test_retry_queue.py#L50)

## 文件 SHA-256

```json
{
  "README.md": "bac73059cdd693e06ed58461b9b926fbc0aec601482af1fc4fc50053a6109906",
  "__init__.py": "e32755f0d241922a2fe762b0b98dfaee58c735acb5e36675259fb474b1f62aa9",
  "__main__.py": "6511c24f9c0432c4d867ee2f325f82fdc1ac948be6314f8fbaa3d1a725bc9a76",
  "api.py": "8541afae3506dc532b50a67fc6136b72a52f57822727a19cd5474fef9a4b428e",
  "app_queue.py": "bb24c31aee549ff0e3fb238280367dc703c3c43aa50625a88998ee622652fdc2",
  "display_equations.py": "4885c74f395a17480272994706c4e8fc9c8f7cd563b1a46269ab2dd67801f2c3",
  "formula_only.py": "35ba56486b823c10c69ee9ad78c0bb56d58055c518857ae493b817905744fda2",
  "formula_pilot.py": "95255727243a1aa1e7885f24f28a6a42a005854292d142a45ca480bac9b76d46",
  "formula_queue.py": "a265268dfad4b891c5a5a52aeb8aac7a2bd07e60d1b86c8766210a5bf5ee138e",
  "formula_results.py": "60a8a5928d3963764ffcc5628a00ab2b3aa62f7218e3d409a1934db543a95ff2",
  "interface.json": "8e0d401fb96ed2f97e37a0a6a1c7b99b830105d545f0a6e25bf63e1ab8f0d0fc",
  "legacy_receipts.py": "604acb8fd971a278a27d9811586e197b39a96026820c2a6381f2a58951687e6f",
  "owner.py": "fa46c46e2994043b34d3728425eb43c1bd9c63f8f0f4faa9b9d09433064b0567",
  "pro_menu.py": "f710edc7315bdcc2e295386205b0d71bdfda577ed7665428777454cb20939fb4",
  "pyproject.toml": "1f09280e38fbb1a5e636044b70f45e348449facc99ec76484c71cbbbd0ced8a8",
  "retry_queue.py": "256ec1e8561b9b0f79d0ee3d64ccf46e394089e972d05bde7c7ee13adb79a4a0",
  "scope.py": "886ca1522d1be1ff118b71f25a15361ebe7b4475b8fa9a50af550223452f6bf1",
  "tests/__init__.py": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "tests/test_app_queue.py": "0578d89ca2dd9881eaf0cd3f5f31db2ec1305c772a0dd90e73a3d9321d040b04",
  "tests/test_display_equations.py": "6270253739f70c8549aa2af7d5b3e0f152e0bf0df0ff981720a3aaf6f6a69f14",
  "tests/test_formula_only.py": "0419cf20cdbc0617977bb769104298aaddb53dfe387ff06abc1202925723e95f",
  "tests/test_owner.py": "54eab83a9c938a0831c03ce97289bf2d4c93b2e542214bec3cd1de0b78cfb60f",
  "tests/test_pro_menu.py": "5958e1d6c36b8420791e20e5824a348d63b952cbbf3846aea37ebc6b94d17a42",
  "tests/test_project_entry.py": "1cf54f82ad0fb2feb435cd416378c013ff3e7f224b14652595b1038f25791873",
  "tests/test_report_regressions.py": "8e6bd1c90f99015d4edfa9ec2de2138a3dedd9e654da5715d41855d3bbd30f4d",
  "tests/test_retry_queue.py": "3332fdaf50cae244e26ba9adb63572224845cf5b2d2533c8f185243ecd5e6e78"
}
```
