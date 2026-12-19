# Focused isolated test run

Command: `python -m unittest discover -s isolated_story_path -p 'test_*' -v`

Python: 3.12.16; synthetic data except the DIACABS pilot fixture.

```text
test_concurrent_reconstructions_use_unique_same_parent_scratch (test_knowledge_journal.KnowledgeJournalTest.test_concurrent_reconstructions_use_unique_same_parent_scratch) ... ok
test_failure_rolls_back_and_rebuild_does_not_expose_partial_target (test_knowledge_journal.KnowledgeJournalTest.test_failure_rolls_back_and_rebuild_does_not_expose_partial_target) ... ok
test_invalid_sources_and_nonadvancing_clock_fail_closed (test_knowledge_journal.KnowledgeJournalTest.test_invalid_sources_and_nonadvancing_clock_fail_closed) ... ok
test_mixed_date_file_rejected_before_any_journal_write (test_knowledge_journal.KnowledgeJournalTest.test_mixed_date_file_rejected_before_any_journal_write) ... ok
test_new_recording_does_not_backdate_reconstructed_metadata (test_knowledge_journal.KnowledgeJournalTest.test_new_recording_does_not_backdate_reconstructed_metadata) ... ok
test_real_import_replay_story_and_historical_cutoffs (test_knowledge_journal.KnowledgeJournalTest.test_real_import_replay_story_and_historical_cutoffs) ... ok
test_reconstruction_detects_row_evidence_disagreement (test_knowledge_journal.KnowledgeJournalTest.test_reconstruction_detects_row_evidence_disagreement) ... ok
test_reinstate_and_nse_date_boundary (test_knowledge_journal.KnowledgeJournalTest.test_reinstate_and_nse_date_boundary) ... ok
test_reinstatement_link_must_be_current_retraction_of_same_date (test_knowledge_journal.KnowledgeJournalTest.test_reinstatement_link_must_be_current_retraction_of_same_date) ... ok
test_reinstatement_transition_table_and_links (test_knowledge_journal.KnowledgeJournalTest.test_reinstatement_transition_table_and_links) ... ok
test_simultaneous_writers_have_one_initial_winner (test_knowledge_journal.KnowledgeJournalTest.test_simultaneous_writers_have_one_initial_winner) ... ok
test_source_to_replay_story_and_versioned_events (test_knowledge_journal.KnowledgeJournalTest.test_source_to_replay_story_and_versioned_events) ... ok
test_diacabs_story_reports_weekly_gate_and_does_not_claim_point_in_time (test_story_time_demo.SnapshotExperiment.test_diacabs_story_reports_weekly_gate_and_does_not_claim_point_in_time) ... ok
test_late_observation_and_retraction_do_not_change_earlier_snapshot (test_story_time_demo.SnapshotExperiment.test_late_observation_and_retraction_do_not_change_earlier_snapshot) ... ok
test_weekly_gate_controls_comparison_output (test_story_time_demo.SnapshotExperiment.test_weekly_gate_controls_comparison_output) ... ok
test_activation_failure_rolls_back_audit_and_pointer (test_versioned_event_store.VersionsTest.test_activation_failure_rolls_back_audit_and_pointer) ... ok
test_direct_activation_requires_reason_and_exact_run (test_versioned_event_store.VersionsTest.test_direct_activation_requires_reason_and_exact_run) ... ok
test_incomplete_or_wrong_legacy_snapshot_is_rejected (test_versioned_event_store.VersionsTest.test_incomplete_or_wrong_legacy_snapshot_is_rejected) ... ok
test_legacy_history_and_new_events_coexist_until_explicit_activation (test_versioned_event_store.VersionsTest.test_legacy_history_and_new_events_coexist_until_explicit_activation) ... ok
test_simultaneous_activations_are_serialized (test_versioned_event_store.VersionsTest.test_simultaneous_activations_are_serialized) ... ok

----------------------------------------------------------------------
Ran 20 tests in 11.307s

OK
```

The full project suite was not rerun. These results do not establish knowledge-time or migration acceptance.
