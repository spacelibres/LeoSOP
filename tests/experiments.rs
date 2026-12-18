use leosop::monte_carlo::sweep_snr;

#[test]
fn sweep_seed_also_controls_noise() {
    let run = || sweep_snr(8, (5., 15.), 3, 10, 42).error_3d_mean;
    assert_eq!(run(), run());
}

#[cfg(feature = "native")]
#[test]
fn experiment_replays_and_exposes_miscalibration() {
    let run = |scenario: &str| {
        let output = std::process::Command::new(env!("CARGO_BIN_EXE_leosop"))
            .args([
                "experiment",
                "--trials",
                "40",
                "--n-epochs",
                "8",
                "--scenario",
                scenario,
            ])
            .output()
            .unwrap();
        assert!(
            output.status.success(),
            "{}",
            String::from_utf8_lossy(&output.stderr)
        );
        serde_json::from_slice::<serde_json::Value>(&output.stdout).unwrap()
    };
    let matched = run("nominal");
    assert_eq!(matched, run("nominal"));
    let biased = run("bias");
    for r in [&matched, &biased] {
        let n = r["solved"].as_u64().unwrap();
        assert_eq!(n + r["failures"].as_array().unwrap().len() as u64, 40);
        assert_eq!(r["samples"].as_array().unwrap().len() as u64, n);
        assert!(n >= 38);
        let c = r["statistics"]["coverage"].as_f64().unwrap();
        let ci = &r["statistics"]["wilson95"];
        assert!(ci[0].as_f64().unwrap() <= c && c <= ci[1].as_f64().unwrap());
    }
    assert!(matched["statistics"]["coverage"].as_f64().unwrap() > 0.8);
    assert!(biased["statistics"]["coverage"].as_f64().unwrap() < 0.4);
    assert!(
        biased["statistics"]["p95_h_m"].as_f64().unwrap()
            > matched["statistics"]["p95_h_m"].as_f64().unwrap()
    );
}

#[cfg(feature = "native")]
#[test]
fn bad_batch_configuration_is_rejected() {
    for args in [
        ["--trials", "0"],
        ["--trials", "10001"],
        ["--seed", "4294967295"],
        ["--lat", "91"],
    ] {
        let r = std::process::Command::new(env!("CARGO_BIN_EXE_leosop"))
            .arg("experiment")
            .args(args)
            .output()
            .unwrap();
        assert!(!r.status.success());
        assert!(r.stdout.is_empty());
    }
}
