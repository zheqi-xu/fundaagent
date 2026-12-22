# Code provenance

The sources below come from experiment 1 at commit 77a5095ec0b822f5b85874af97e119ae6d7b272a. The first digest covers the original file. A different second digest identifies a packaged extract. The statistical endpoints and verification rules are unchanged.

| File | Original SHA-256 | Packaged SHA-256 | Treatment |
| --- | --- | --- | --- |
| base.py | 6abe566665b749ad007daa68128caea8e22e931aaad19e233d538c64765e61d2 | 304781921ea42f91a234c908699679e605d4498987df74c2f2e5d8dca18b4871 | Offline extract. Historical archive entry points and I/O omitted. |
| dev_metrics.py | 7be510641eb71c3f97de78f53fc6a0073a137217243a8a8e10d1bcc265cbf2d2 | 7be510641eb71c3f97de78f53fc6a0073a137217243a8a8e10d1bcc265cbf2d2 | Unchanged |
| eligibility.py | de0bd94a5324277a6d623f6baca90867bcb7249c3c3d51083de3d58406213573 | de0bd94a5324277a6d623f6baca90867bcb7249c3c3d51083de3d58406213573 | Unchanged |
| fin_program.py | be62ba1a3906d399534b499eb034c518fa684154456456d5b2fa0e29e16bb40a | be62ba1a3906d399534b499eb034c518fa684154456456d5b2fa0e29e16bb40a | Unchanged |
| m5_adapted.py | 88ce5cceb97ddd595d295615c46d9416dee9e8320f3502be3ebea987c739cbfa | 88ce5cceb97ddd595d295615c46d9416dee9e8320f3502be3ebea987c739cbfa | Unchanged |
| m5_adapter.py | 64c5995646ad87d8d2cd827b7bf237008c62f612d0b13dfa65579dec9cd6f844 | e99195db5c045e9cfd760f8913417c0d2eaba87344efe5452e947ef936ab45e7 | 公开版已遮盖路径，原文件 SHA-256 为 64c5995646ad87d8d2cd827b7bf237008c62f612d0b13dfa65579dec9cd6f844。 Requires an explicitly supplied directory. The underlying F024 component is excluded. |
| r13_audit.py | f6f8a3b2085c6092362cfb9ae2549a342ff1da525b082611eb07d24da0cfe113 | 614185b072046d4bf84ad5bc6e7bf5635aa57dc7ccf3e5c0ade0f3e4918eba5a | Offline extract. Historical archive entry points and I/O omitted. |
| r13_dispatch.py | d132cef080759411861e2c8109cade0752ed2f33772f58427776169b2bf69db5 | 902e3ef32fdf31f130691f3b5b5eeaca43296af457286bee8aff407f5083827a | M5-native requires an external component and explicit include_native=True. Default calls omit this arm entirely. |
| r13_render.py | 7bbd3b9ba929accbcfabc12d88ac4aa0dc50d73f197ac709cb5bd5f58049d81b | 7bbd3b9ba929accbcfabc12d88ac4aa0dc50d73f197ac709cb5bd5f58049d81b | Unchanged |
| r13_units.py | 5622e4e7c33bd0bd4479b94fbe39741babed80b7d12f8f369488d27435084e8b | 5622e4e7c33bd0bd4479b94fbe39741babed80b7d12f8f369488d27435084e8b | Unchanged |
| r13_x.py | ac8c9abfed7e5508b57be829d0b47c843a5e4accddc8707d9c3c9f5adc5fc8ac | ac8c9abfed7e5508b57be829d0b47c843a5e4accddc8707d9c3c9f5adc5fc8ac | Unchanged |
| r14_extreme.py | 2ebbdd2a3ec30f3db8a01cc6d29d528bad5687a7741c2b27849f8d46f6e232db | 2ebbdd2a3ec30f3db8a01cc6d29d528bad5687a7741c2b27849f8d46f6e232db | Unchanged |
| r14_units.py | 45962d0ae7625b61c5367f0300db15bece38ac43b5a8f3cfa4348ec3f01a8cdf | 45962d0ae7625b61c5367f0300db15bece38ac43b5a8f3cfa4348ec3f01a8cdf | Unchanged |
| r15_blindcheck.py | 4d333ab30b80c3ae8458b5eb6b8804fb0ca0925c8e19b7cbdc9934cbb5fb7fb3 | 4c5ca641e95e85669b28817f14d1b06b6a608df87c304460388bebb19d1170ed | Offline extract. Historical archive entry points and I/O omitted. |
| r15_release_check.py | a9affa5759ffaddcc2103721154e453d22e8a986702c86a3bb2bd4371096d9f1 | d500c34b1b0ed64159d941c548a43747520467ad1a62faeb852d4fc30e22c6ba | Offline extract. Historical archive entry points and I/O omitted. |
| r16_drift.py | d5ce3efb9230196b286d4860b30ea9e591a75834c5a6107fd86895daa6271b7f | c80b7276ce7b49cc55ef1f2bab7f6b4f4e643ea43e33a3623c56d7b47501ced3 | Offline extract. Historical archive entry points and I/O omitted. |
| r16_drift_tests.py | 321a7d849991bf6bf1f1686920023cc01980b6f687090ae88f697e135228634c | 02022083acc9b863f4ac8037cc4b6fa61ec8017657ef51ff6ba65540da40a257 | Offline extract. Historical archive entry points and I/O omitted. |
| r16_primary.py | 5412bb9622fd6205738177f3554fdc0c810087568726bd6d366760e7c76643b1 | 5412bb9622fd6205738177f3554fdc0c810087568726bd6d366760e7c76643b1 | Unchanged |
| r16_primary_tests.py | 686ecbacdae39cd1aebfe755b639fbe21ee83c39e22a42756970f0d7251cea7e | 686ecbacdae39cd1aebfe755b639fbe21ee83c39e22a42756970f0d7251cea7e | Unchanged |
| r16_propagated.py | 73fbf3f1a8009f6cf329dfd39805067b7ed62c2fa1666782b6b3d7f812b7961b | 73fbf3f1a8009f6cf329dfd39805067b7ed62c2fa1666782b6b3d7f812b7961b | Unchanged |
| r16_recovery.py | bf0731027be1c61ac5cae1c5a8af09a0fb7e2a1aab008c1244fc0cab55ad90bc | bf0731027be1c61ac5cae1c5a8af09a0fb7e2a1aab008c1244fc0cab55ad90bc | Unchanged |
| r16_recovery_tests.py | bc7ed8e4a54aa324cde4d9a234a3d8381fea3d9cdf149411b1a09b9ba2fe7579 | bc7ed8e4a54aa324cde4d9a234a3d8381fea3d9cdf149411b1a09b9ba2fe7579 | Unchanged |
| r16_xgate.py | f4e36d8b046ae53a4547b413e8d08ca4ce2c83b4f158e6e66c41640a91792166 | 939a1729c97351edfe4d986a44a1dc37bbeed2049111546e7377aa045e4ae502 | In-memory expected and actual packet check only. PINS records historical digests, not the packaged code. |
| r17_gate.py | 4fee8bea70a3149c091da44c25dcfc0012db2d33bf60fa347570ceb218afb61c | 536441c79055eda39fa10114968a4a3faebb3e2b2bac506e00e5a56128aa155d | Offline extract. Historical archive entry points and I/O omitted. |
| r17_hypotheses.py | fafdc4888e8fa70a39bde75998f4a1cb7d0de0ba229da8113f7a6af03cadfebf | fafdc4888e8fa70a39bde75998f4a1cb7d0de0ba229da8113f7a6af03cadfebf | Unchanged |
| r17_observe.py | 9f788a6981354bd227d65df27ca5eceeb9e9392cfc07c6d087f1fa9cf96fcfd9 | cf66e2378c36fbd3996d7154180c8479dd43ccffa8e59e71c1ce4a6e3fa27e6b | Offline extract. Historical archive entry points and I/O omitted. |
| r17_results.py | 7cd24a77af2cecce1e83a2093c52f794d4f980b423ac552d77bcefdeb75f8ac3 | b58271211931c5ab617d6c4098ecf8b20d618683c9a0697069c9cec916fbb57a | Offline extract. Historical archive entry points and I/O omitted. |
| r17_secondary.py | 09a9ba059a054d7dd1bcaeddeb906a04a4434a4bd8865b34e61c9966bd33d183 | 09a9ba059a054d7dd1bcaeddeb906a04a4434a4bd8865b34e61c9966bd33d183 | Unchanged |
| r17_secondary_tests.py | 5886fee12cffd7e025b91d54613e84ee8c0a7ea0508eb71640bd0595e1217484 | 5886fee12cffd7e025b91d54613e84ee8c0a7ea0508eb71640bd0595e1217484 | Unchanged |
| r3_dev.py | 3a19173c75c8c527ed6f470dff5db9ddc0a7cbd5394439f48b7adcf24c0315cd | d37893f122c0634242a682ab34d3e00c9b1d6ddba39905154d34d2d000f14307 | Offline extract. Historical archive entry points and I/O omitted. |
| r3_graph.py | ac21ffc48d37c33f5f29ed8d7f8ef91f8ade28a05589f8615d2a8cef6c70d0e5 | ac21ffc48d37c33f5f29ed8d7f8ef91f8ade28a05589f8615d2a8cef6c70d0e5 | Unchanged |
| r3_screen.py | 840fb05b55fdab285490d0e098349c7e6c8c9a5490c69d76a4d7770f35ff7f31 | 840fb05b55fdab285490d0e098349c7e6c8c9a5490c69d76a4d7770f35ff7f31 | Unchanged |
| r3_xbuild.py | 12e96eb2d53554fe56efc2fd781deaee27f4d752a1b688a8e1f76a158b09df77 | b5f7b44def7dbd537aa65e4f784a795812a0fe5ba1f99a6fb287840e5113fbe9 | Offline extract. Historical archive entry points and I/O omitted. |
| r4_metrics.py | 35855a26067965a49aa57ee3ffcc48e3a78181df6d8d39f370de194047a96d16 | 35855a26067965a49aa57ee3ffcc48e3a78181df6d8d39f370de194047a96d16 | Unchanged |
| r4_pilot.py | a33b668ef616ee825d8f92600670ecf33e542076a84184e8e7a2325bcd7e77b0 | 7db9640ae3acc1fde61cbe4a7c69880ca8f43021836aeafc9f02f58c93db2c21 | Offline extract. Historical archive entry points and I/O omitted. |
| r4_prompts.py | 46ea5ba63018826ea26d9efa94231bcf74b7bb64c4a5c642257fde87c14181a0 | 46ea5ba63018826ea26d9efa94231bcf74b7bb64c4a5c642257fde87c14181a0 | Unchanged |
| r5_api.py | 7ae0ea42d058039b7166278efc4a7da6deb6f809038425ae351bc53ef49de5b2 | f178a0d24815ad04b59f427bb88b48decc30fd96225d03037a313ac9f33047e5 | Offline extract. Historical archive entry points and I/O omitted. |
| r5_batch.py | 7dd80c8856860d538d4c9580b22cc8a3434d065f2930b7451e94a1aaf725dae9 | 0c6cadb25be188e6f21878f9281668804546b34a9fb01d21df92e9cee17249e4 | Offline extract. Historical archive entry points and I/O omitted. |
| r5_metrics.py | 7b621a99c183f8596fba5e8578edde6d6048f5b1afaff2d8d18dabc6f1942ac3 | 7b621a99c183f8596fba5e8578edde6d6048f5b1afaff2d8d18dabc6f1942ac3 | Unchanged |
| r5_metrics_tests.py | c67499fe4c9c1eeb7b4b1c8809bcfc5683d039850dce669809f81655c2323c5d | c67499fe4c9c1eeb7b4b1c8809bcfc5683d039850dce669809f81655c2323c5d | Unchanged |
| r6_fin.py | ea730365608657443caf4f1c62077c890961599857a32d72ae5b208f93492de9 | b0b1a7526320d1cbedc1e5ec0a8222f94716a7da5dd95d6a043d661149bf25f9 | 公开版已遮盖路径，原文件 SHA-256 为 ea730365608657443caf4f1c62077c890961599857a32d72ae5b208f93492de9。 Only the in-memory adapter is included. |
| r6_fin_tests.py | 045cfc34a1a3e5b8f06bf81ef3a07f0a359fcbc6609701158be4917b231b4bb0 | db2185b7f311746e7a270038ad87be2b42bb56beada516b04c6e57ccc1f71e91 | Offline extract. Historical archive entry points and I/O omitted. |
| r6_propagate.py | e3d971c3f4b765620d8c0a589d31f7f517fb91f12abdcd2d2c8b8922cb1d210f | fd4874232a6080fdae1fae16d6cbc016c111a18ff01ab631cbcf856eaa57c0c9 | Offline extract. Historical archive entry points and I/O omitted. |
| r6_tat.py | a2a054160d70fc0517a09754ecb6e9db04f9dc540d79305ed59e6c64a58a28f8 | 0bb72c3073a793968d81b3a721298e60da8943b12b47e74bb96c95f23facfb2d | 公开版已遮盖路径，原文件 SHA-256 为 a2a054160d70fc0517a09754ecb6e9db04f9dc540d79305ed59e6c64a58a28f8。 Only the in-memory adapter is included. |
| r6_tat_tests.py | cd0fe9e96c65ea070675bda156fa788fbf2f0745092d2c899f8120130927de59 | cd0fe9e96c65ea070675bda156fa788fbf2f0745092d2c899f8120130927de59 | Unchanged |
| r7_fin.py | 1c0d474afb51d5648047010cb27ce8ed7f95fc5d3e280b2bf761469543c18b9e | 1c0d474afb51d5648047010cb27ce8ed7f95fc5d3e280b2bf761469543c18b9e | Unchanged |
| r7_propagate.py | 00aa4dfbd801d1e7b2839cdaf1499e851f60d0957af3d6a3af2a55ccf7c19c0e | ce24ad458a097a0456fa560379b542c43f652673ee431f80d9e879dcf3b712c4 | Offline extract. Historical archive entry points and I/O omitted. |
| r7_tat.py | c2cf04424b4e86b37ee516ce3b465cd83d1a494291aa4119b7012d1b37f2ae5a | c2cf04424b4e86b37ee516ce3b465cd83d1a494291aa4119b7012d1b37f2ae5a | Unchanged |
| r7_tat_tests.py | 29fca1c2d6cbbc9730db6f4881b689237fa4ee0d4cb626ac6dd4abb74fc196ea | 29fca1c2d6cbbc9730db6f4881b689237fa4ee0d4cb626ac6dd4abb74fc196ea | Unchanged |
| r7_training.py | 2683c148d7be15416462affe84af3e7283a30f0f4248d0ffdff6148c6453ed2b | 34ed73f02e8cb3278b3e1d5aab4b579e42f8224f7372907c566a6884d6744dbb | Offline extract. Historical archive entry points and I/O omitted. |
| r9_axis.py | 1899cdb02727029074e2d4e5aba2466b6017d54483c6f9b7aea8a76fc82d7290 | 1899cdb02727029074e2d4e5aba2466b6017d54483c6f9b7aea8a76fc82d7290 | Unchanged |
| r9_cases.py | 7ceb397afcf3eece024bed95bec36463f04c00d49366f93b7a508337b1d0b0c7 | df88ffa9f3b847188d273f017b94279c3a409e31de3121a11dbfb1e971cea91f | Offline extract. Historical archive entry points and I/O omitted. |
| r9_offline.py | 69abc8e98da0522c5ec3c8d275f789cdb1fd402351a6d6cfe0a6b76aaeb9fb3f | 69abc8e98da0522c5ec3c8d275f789cdb1fd402351a6d6cfe0a6b76aaeb9fb3f | Unchanged |
| r9_offline_tests.py | 301a644a22822dcf34b01b52acbdff8fd60e8823dd67a68d2c6e8bf79dd25965 | 301a644a22822dcf34b01b52acbdff8fd60e8823dd67a68d2c6e8bf79dd25965 | Unchanged |
| r9_remote.py | 628c4b12cdfb610ae73cecffc7dcdcb9e8d1041166b9b2d7ff5796e0034de7d7 | 5867b89f4e28e5e0d8ccdff9e6f2af757fd261a234d92ac3bd68f32ace0e39d4 | Offline extract. Historical archive entry points and I/O omitted. |
| r9_train.py | c8664f03dc33173f5387ebae71e7ba93a433b0e4cb07d3bec20a1f4c52fb8347 | a91a621ee4521f333d1554210893ab4bf916a4b0bdf9e6a0f34da87bbfc695e4 | Offline extract. Historical archive entry points and I/O omitted. |
| r9_train_tests.py | 070324820481ba74fe59f57dab122ab873a773d4d889e96b3f036bf3bc1d0560 | 070324820481ba74fe59f57dab122ab873a773d4d889e96b3f036bf3bc1d0560 | Unchanged |
| s1_arithmetic.py | 0fd3c63fbb2317d2c6083f7d332d3adc7fd2d60f0e14dd01e0351e8a94f09331 | 0fd3c63fbb2317d2c6083f7d332d3adc7fd2d60f0e14dd01e0351e8a94f09331 | Unchanged |
| s_faults.py | ac9ec7708cc473ac3ee93323956bbeff849167e432d69ab105c31b42e79801b9 | ac9ec7708cc473ac3ee93323956bbeff849167e432d69ab105c31b42e79801b9 | Unchanged |
| single_docs.py | 25cdbe3fbe3a7d9aa7bb7305ef53140e905c6e0fa12b12768723c8078a0087b3 | 25cdbe3fbe3a7d9aa7bb7305ef53140e905c6e0fa12b12768723c8078a0087b3 | Unchanged |
| x_development.py | 1402d4d18d91272cda4aed54d0479d474bd787eac08532eec16eae4d5688f005 | bb6087be43b7a0b0c68876ad105bade433dfe1dc4b16ddad46abe31d24ef6735 | Offline extract. Historical archive entry points and I/O omitted. |
