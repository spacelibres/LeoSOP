use leosop::receiver::downlink::{Mode, Monitor};
use std::collections::HashSet;

#[test]
fn dense_if_tones_have_the_expected_normalization_and_guard_rejection() {
    // Synthesize time samples independently of the mixer: eight orthogonal
    // tones and a strong guard-band tone exactly at 478.8 MHz.
    let bins = [295, 503, 712, 920, 1128, 1337, 1545, 1753];
    let mut raw = Vec::new();
    for n in 0..2048 {
        let mut z = num_complex::Complex64::default();
        for (i, k) in bins.into_iter().chain([399]).enumerate() {
            z += num_complex::Complex64::from_polar(
                0.01 * (i + 1) as f64,
                std::f64::consts::TAU * (k * n) as f64 / 2048.,
            );
        }
        for x in [z.re, z.im] {
            raw.extend(((x * 32768.).round() as i16).to_le_bytes());
        }
    }
    let m = Monitor::local(&raw, 10).unwrap();
    let v = m.view(0, 0., 0., 0, true).unwrap();
    for (i, c) in v.channels.iter().enumerate() {
        assert!((c.level.unwrap() - 20. * (0.01 * (i + 1) as f32).log10()).abs() < 0.002);
        assert!(c.last.is_none() && !c.live);
        assert!((c.if_mhz - 353.8 - 250. * i as f64).abs() < 1e-9);
    }
    assert_eq!(v.accepted, 0);
    assert!(Monitor::local(&raw[1..], 100).is_err());
    assert!(Monitor::local(&raw, 0).is_err());
    assert!(Monitor::local(&[], 100).is_err());
}

#[test]
fn qin_replays_every_header_and_preserves_real_time_and_duplicate_epochs() {
    let m = Monitor::new(Mode::Qin, 0).unwrap();
    assert_eq!(m.duration_ms(), 7606);
    let first = m.view(0, 0., 0., 0, true).unwrap();
    assert_eq!(first.accepted, 1);
    assert_eq!(
        first.channels[5].last.as_ref().unwrap().gps,
        "1421546977.389157118"
    );
    let end = m.view(7606, 3010., 0., 0, true).unwrap();
    assert_eq!(end.accepted, 1009);
    assert_eq!(end.rejected, 0);
    assert_eq!(end.channels.iter().filter(|c| c.level.is_some()).count(), 1);
    assert_eq!(end.channels[5].points.len(), 256);
    assert_eq!(end.spectrum.len(), 1024);
    let mut epochs = HashSet::new();
    for (i, [dt, _]) in end.channels[5].history.iter().enumerate() {
        let v = m.snapshot(i + 1, 3010., 0., 0, false).unwrap();
        assert_eq!(v.elapsed_ms, 7606 + *dt as i32);
        let row = v.channels[5].last.as_ref().unwrap();
        assert_eq!(row.index, i + 1, "at {dt}");
        assert_eq!(row.satellite, 31848);
        assert!((row.toa_s - 3.0100443604770004) * 1000. <= v.elapsed_ms as f64);
        epochs.insert((
            row.gps.clone(),
            row.xyz.map(f64::to_bits),
            row.velocity.map(f32::to_bits),
        ));
    }
    assert_eq!(epochs.len(), 993);
    let a = m.snapshot(655, 0., 0., 0, false).unwrap();
    let b = m.snapshot(656, 0., 0., 0, false).unwrap();
    assert_eq!(a.elapsed_ms, b.elapsed_ms);
    let t = |v: &leosop::receiver::downlink::View| v.channels[5].last.as_ref().unwrap().toa_s;
    assert!((t(&b) - t(&a) - 0.000886761520).abs() < 1e-12);
    assert!(m.snapshot(0, 0., 0., 0, false).is_err());
    assert!(m.view(7607, 0., 0., 0, true).is_err());
    assert!(m.view(0, 0., f64::NAN, 0, true).is_err());
    assert!(Monitor::new(Mode::Qin, 1).is_err());
}

#[test]
fn mixed_replay_handover_expiration_and_rewind() {
    let m = Monitor::new(Mode::Video, 0).unwrap();
    let opening = m.view(0, 3010., 0., 0, false).unwrap();
    let ch5 = opening.channels[4].last.as_ref().unwrap();
    assert_eq!(ch5.gps, "1421546979.286465766");
    assert!((ch5.xyz[0] + 484339.1).abs() < 0.05);
    for (ms, ch) in [
        (0, 5),
        (3125, 8),
        (6250, 8),
        (9375, 8),
        (12500, 1),
        (14035, 3),
        (15625, 6),
        (18750, 3),
        (21875, 1),
        (25000, 6),
        (30736, 5),
    ] {
        assert_eq!(m.view(ms, 3010., 0., 0, false).unwrap().selected, ch);
    }
    for (t, expected) in [
        (0, vec![5, 8]),
        (14000, vec![1, 3, 6]),
        (30700, vec![]),
        (10999, vec![5, 8]),
        (11000, vec![1, 3, 6]),
        (26000, vec![]),
    ] {
        let v = m.view(t, 3010., 0.1, 1, true).unwrap();
        assert_eq!(
            v.channels
                .iter()
                .filter(|c| c.live)
                .map(|c| c.channel)
                .collect::<Vec<_>>(),
            expected
        );
        assert_eq!(v.accepted + v.rejected + v.missed, v.tested);
        assert!(!v.synchronized_field_pair && v.receiver_fix.is_none());
        assert!(v.spectrum.iter().zip(&v.peak).all(|(s, p)| s <= p));
        if t >= 26000 {
            assert_eq!(v.tested, 1200);
            assert_eq!(v.rejected, 0);
            for c in v.channels {
                let pair = c.last.unwrap().pair;
                assert_eq!(pair.reset_ok, [true, false]);
                assert!(!pair.absolute_integer_origin_verified);
                assert!((pair.time_error_mm - 29.9792458).abs() < 1e-5);
                assert!(
                    (pair.phase_error_mm - pair.time_error_mm - pair.wavelength_mm).abs() < 1e-5
                );
            }
        }
    }
}

#[test]
fn eight_simultaneous_channels_and_selective_attenuation() {
    for mask in [0, 0b1000_0010] {
        let m = Monitor::new(Mode::All, mask).unwrap();
        let v = m.view(500, 0., 0., 0, false).unwrap();
        assert_eq!(v.live, 8 - mask.count_ones() as usize);
        assert_eq!(v.tested, 48);
        let end = m.view(31868, 3010., 0., 0, false).unwrap();
        assert_eq!(end.tested, 319 * 8);
        assert_eq!(end.missed, 319 * mask.count_ones() as usize);
        assert_eq!(end.accepted, end.tested - end.missed);
        assert_eq!(end.rejected, 0);
        for (i, c) in v.channels.iter().enumerate() {
            assert_eq!(c.live, mask & (1 << i) == 0);
            if let Some(b) = &c.last {
                assert_eq!(b.pair.reset_ok, [true, true]);
                assert_eq!(b.pair.true_delta_m, 0.);
            }
        }
    }
}
