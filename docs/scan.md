# Scan of 10 open-source projects

Main-branch commits from 1 January 2025 to 26 December 2026, each compared with the one before it.

| Project | Commits | Changed a task file | Errors | Commits with errors | Errors with a caller found | Warnings |
|---|---|---|---|---|---|---|
| [mozilla/addons-server](https://github.com/mozilla/addons-server) | 5,281 | 153 | 11 | 7 | 7 | 19 |
| [langgenius/dify](https://github.com/langgenius/dify) | 12,246 | 357 | 8 | 6 | 6 | 33 |
| [openedx/edx-platform](https://github.com/openedx/edx-platform) | 2,134 | 150 | 7 | 4 | 6 | 31 |
| [mozilla/kitsune](https://github.com/mozilla/kitsune) | 1,404 | 58 | 6 | 3 | 6 | 11 |
| [paperless-ngx/paperless-ngx](https://github.com/paperless-ngx/paperless-ngx) | 1,225 | 90 | 2 | 2 | 0 | 13 |
| [makeplane/plane](https://github.com/makeplane/plane) | 1,918 | 102 | 6 | 5 | 5 | 8 |
| [pretix/pretix](https://github.com/pretix/pretix) | 3,011 | 146 | 4 | 1 | 4 | 9 |
| [readthedocs/readthedocs.org](https://github.com/readthedocs/readthedocs.org) | 1,049 | 120 | 1 | 1 | 1 | 17 |
| [saleor/saleor](https://github.com/saleor/saleor) | 1,034 | 83 | 2 | 2 | 2 | 35 |
| [apache/superset](https://github.com/apache/superset) | 9,600 | 108 | 1 | 1 | 1 | 14 |
| **Total** | **38,902** | **1,367** | **48** | **32** | **38** | **190** |

## How to read this

- An error means: if these two versions had been deployed back to back while matching jobs were queued, those
  jobs would have been lost, crashed, or run with wrong data.
- It does **not** mean the project had an outage. Teams may drain their queues or handle this in other ways,
  and some of these projects ship releases rather than single commits.
- `arg-renamed` is the least certain rule. If callers pass the value by position and it still means the same thing,
  as in edx-platform's `publish_log_pk` to `publish_log_id`, old jobs keep working.

## Every error

| Date | Commit | Rule | Task | Caller found |
|---|---|---|---|---|
| 2026-09-25 | [addons-server@9013397d](https://github.com/mozilla/addons-server/commit/9013397d1f4b593d9930cca4f9faee65c92802bf) | new-required-arg | `wait_for_scanner_results` | yes |
| 2026-05-19 | [addons-server@dc33cd65](https://github.com/mozilla/addons-server/commit/dc33cd65c9c634fb5cd4b35cd6f3d5212ddcd2dd) | arg-removed | `soft_block_versions` | yes |
| 2026-05-05 | [addons-server@889e79cb](https://github.com/mozilla/addons-server/commit/889e79cb12e7659fe1ad7ed85339919d4f41e08c) | arg-removed | `create_support_ticket` | yes |
| 2026-05-05 | [addons-server@889e79cb](https://github.com/mozilla/addons-server/commit/889e79cb12e7659fe1ad7ed85339919d4f41e08c) | args-shifted | `create_support_ticket` | yes |
| 2026-01-14 | [addons-server@0c6269dc](https://github.com/mozilla/addons-server/commit/0c6269dc6e919c2e707b3a91dee9aa146f794708) | task-renamed | `call_source_builder` |  |
| 2025-09-05 | [addons-server@10e3f72b](https://github.com/mozilla/addons-server/commit/10e3f72b15fac2c9eaa61bcd735ca26e7a5a7551) | new-required-arg | `duplicate_addon_version_for_rollback` | yes |
| 2025-09-01 | [addons-server@902a5fa8](https://github.com/mozilla/addons-server/commit/902a5fa8e60bf87aa6b493ed9c4dc76b8f7ac2e5) | task-renamed | `mark_yara_query_rule_as_completed_or_aborted` |  |
| 2025-09-01 | [addons-server@902a5fa8](https://github.com/mozilla/addons-server/commit/902a5fa8e60bf87aa6b493ed9c4dc76b8f7ac2e5) | task-renamed | `run_yara_query_rule` |  |
| 2025-09-01 | [addons-server@902a5fa8](https://github.com/mozilla/addons-server/commit/902a5fa8e60bf87aa6b493ed9c4dc76b8f7ac2e5) | task-renamed | `run_yara_query_rule_on_versions_chunk` |  |
| 2025-02-04 | [addons-server@d8ac069e](https://github.com/mozilla/addons-server/commit/d8ac069eef1aafa88ff57a36fecebb0758f35ee2) | arg-removed | `upload_filter` | yes |
| 2025-02-04 | [addons-server@d8ac069e](https://github.com/mozilla/addons-server/commit/d8ac069eef1aafa88ff57a36fecebb0758f35ee2) | arg-renamed | `upload_filter` | yes |
| 2026-08-25 | [dify@1afac216](https://github.com/langgenius/dify/commit/1afac216902a3a41a8e4903158fccbcfbacf582e) | arg-renamed | `ensure_new_agent_beta_participation_task` | yes |
| 2026-08-25 | [dify@1afac216](https://github.com/langgenius/dify/commit/1afac216902a3a41a8e4903158fccbcfbacf582e) | new-required-arg | `ensure_new_agent_beta_participation_task` | yes |
| 2025-12-09 | [dify@9affc546](https://github.com/langgenius/dify/commit/9affc546c6a3cc26fc804d9a925137522e0d7b0a) | args-shifted | `delete_segment_from_index_task` | yes |
| 2025-12-09 | [dify@9affc546](https://github.com/langgenius/dify/commit/9affc546c6a3cc26fc804d9a925137522e0d7b0a) | new-required-arg | `delete_segment_from_index_task` | yes |
| 2025-09-18 | [dify@85cda47c](https://github.com/langgenius/dify/commit/85cda47c70acd6e2e09f3e2fa74a413950186ffe) | new-required-arg | `retry_document_indexing_task` | yes |
| 2025-08-20 | [dify@cfefe4f7](https://github.com/langgenius/dify/commit/cfefe4f738301701535ba1fa58da0f0f3f0273c7) | task-renamed | `send_enterprise_email_task` |  |
| 2025-07-28 | [dify@5c5f61b2](https://github.com/langgenius/dify/commit/5c5f61b2aaeeb048deaa5730222a7591d000b600) | arg-renamed | `batch_create_segment_to_index_task` | yes |
| 2025-03-25 | [dify@43753c8e](https://github.com/langgenius/dify/commit/43753c8e9a6102525d09849650f33ce796e21057) | task-renamed | `send_document_clean_notify_task` |  |
| 2026-04-28 | [edx-platform@7694a683](https://github.com/openedx/edx-platform/commit/7694a6836ee1e3e34945b554685da9fa1fa0be81) | arg-renamed | `send_events_after_publish` | yes |
| 2025-10-13 | [edx-platform@3db4399f](https://github.com/openedx/edx-platform/commit/3db4399f7451f9fccca26494f873d5550dc9afb1) | arg-removed | `migrate_from_modulestore` | yes |
| 2025-08-14 | [edx-platform@ec72dc79](https://github.com/openedx/edx-platform/commit/ec72dc79989371c5a40d56e0365da2259ea8d266) | task-renamed | `handle_create_or_update_xblock_upstream_link` |  |
| 2025-04-11 | [edx-platform@11bab7d2](https://github.com/openedx/edx-platform/commit/11bab7d2eda70d385aa46efbae74a7a4fd2f5801) | arg-removed | `update_library_collection_index_doc` | yes |
| 2025-04-11 | [edx-platform@11bab7d2](https://github.com/openedx/edx-platform/commit/11bab7d2eda70d385aa46efbae74a7a4fd2f5801) | arg-renamed | `update_library_collection_index_doc` | yes |
| 2025-04-11 | [edx-platform@11bab7d2](https://github.com/openedx/edx-platform/commit/11bab7d2eda70d385aa46efbae74a7a4fd2f5801) | arg-removed | `update_library_container_index_doc` | yes |
| 2025-04-11 | [edx-platform@11bab7d2](https://github.com/openedx/edx-platform/commit/11bab7d2eda70d385aa46efbae74a7a4fd2f5801) | args-shifted | `update_library_container_index_doc` | yes |
| 2026-08-05 | [kitsune@9a9f7008](https://github.com/mozilla/kitsune/commit/9a9f70085140e1a17f255351de46a5248c591e7a) | arg-renamed | `delete_document` | yes |
| 2026-08-05 | [kitsune@9a9f7008](https://github.com/mozilla/kitsune/commit/9a9f70085140e1a17f255351de46a5248c591e7a) | arg-removed | `sync_documents` | yes |
| 2026-08-05 | [kitsune@9a9f7008](https://github.com/mozilla/kitsune/commit/9a9f70085140e1a17f255351de46a5248c591e7a) | arg-renamed | `sync_documents` | yes |
| 2025-08-15 | [kitsune@66271376](https://github.com/mozilla/kitsune/commit/662713762737a16989811ca481c5c4a14a231b7b) | arg-removed | `send_reviewed_notification` | yes |
| 2025-08-15 | [kitsune@66271376](https://github.com/mozilla/kitsune/commit/662713762737a16989811ca481c5c4a14a231b7b) | args-shifted | `send_reviewed_notification` | yes |
| 2025-04-01 | [kitsune@09ebaa37](https://github.com/mozilla/kitsune/commit/09ebaa3795c3bd19ace7f7bd8f0e6f539f479de5) | arg-renamed | `process_unprocessed_account_events` | yes |
| 2025-12-12 | [paperless-ngx@5af3039d](https://github.com/paperless-ngx/paperless-ngx/commit/5af3039d62625f0a6fc6ec1997041536ab339554) | task-renamed | `send_webhook` |  |
| 2025-01-13 | [paperless-ngx@5821033e](https://github.com/paperless-ngx/paperless-ngx/commit/5821033e3d2acb1875edaf391567256140972df8) | task-renamed | `update_document_archive_file` |  |
| 2026-10-17 | [plane@b617446d](https://github.com/makeplane/plane/commit/b617446d1461d40a84acaac9a53251eecfdc81c6) | new-required-arg | `analytic_export_task` | yes |
| 2025-10-23 | [plane@68aa2fe0](https://github.com/makeplane/plane/commit/68aa2fe0b8d889dfde5ca8793a71d59479029fb7) | arg-renamed | `page_transaction` | yes |
| 2025-10-23 | [plane@68aa2fe0](https://github.com/makeplane/plane/commit/68aa2fe0b8d889dfde5ca8793a71d59479029fb7) | arg-renamed | `page_transaction` | yes |
| 2025-08-24 | [plane@935e4b5c](https://github.com/makeplane/plane/commit/935e4b5c33cbadf6df11821d0cd6ee259bb7ac09) | task-renamed | `delete_api_logs` |  |
| 2025-04-29 | [plane@baabb826](https://github.com/makeplane/plane/commit/baabb8266958d0ab61b6c6fd271dcf4831417a98) | arg-renamed | `webhook_send_task` | yes |
| 2025-04-02 | [plane@d9e3405f](https://github.com/makeplane/plane/commit/d9e3405f5ad3f2831ae97c9c55c805db914bbd48) | arg-removed | `magic_link` | yes |
| 2026-03-17 | [pretix@df0b580d](https://github.com/pretix/pretix/commit/df0b580dd6119d953ecff6eb40c0f9b175293226) | args-shifted | `export` | yes |
| 2026-03-17 | [pretix@df0b580d](https://github.com/pretix/pretix/commit/df0b580dd6119d953ecff6eb40c0f9b175293226) | new-required-arg | `export` | yes |
| 2026-03-17 | [pretix@df0b580d](https://github.com/pretix/pretix/commit/df0b580dd6119d953ecff6eb40c0f9b175293226) | new-required-arg | `export` | yes |
| 2026-03-17 | [pretix@df0b580d](https://github.com/pretix/pretix/commit/df0b580dd6119d953ecff6eb40c0f9b175293226) | new-required-arg | `export` | yes |
| 2025-10-06 | [readthedocs.org@59c95b67](https://github.com/readthedocs/readthedocs.org/commit/59c95b67eb92882610b9c26bf165de013209b1da) | new-required-arg | `set_builder_scale_in_protection` | yes |
| 2025-12-18 | [saleor@296b1444](https://github.com/saleor/saleor/commit/296b14445b8f4d5a0720f13819f9eddcb0eeabeb) | arg-removed | `generate_deferred_payloads` | yes |
| 2025-06-20 | [saleor@4815c549](https://github.com/saleor/saleor/commit/4815c54985113204e8370c0d86451c89ad69ad65) | args-shifted | `set_order_search_document_values` | yes |
| 2026-08-11 | [superset@d570335f](https://github.com/apache/superset/commit/d570335f6779f859799eae08ab2f693eecbfe819) | arg-renamed | `sync_database_permissions` | yes |
