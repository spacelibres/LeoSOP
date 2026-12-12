use leosop::code5::{directory_crc_ok, load_real_frames, parse_frame, satellite_geodetic};

#[test]
fn real_2025_02_23_code5_frames_parse() {
    let file = load_real_frames().unwrap();
    assert_eq!(file.frames.len(), 31);
    assert_eq!(file.frames.iter().map(|f| f.q).sum::<u32>(), 110);
    assert_eq!(
        file.frames
            .iter()
            .map(|f| f.sat_id)
            .collect::<std::collections::BTreeSet<_>>()
            .len(),
        2
    );

    let mut max_lat = 0.0f64;
    let mut max_lon = 0.0f64;
    let mut max_alt = 0.0f64;
    let mut max_pos = 0.0f64;
    let mut max_vel = 0.0f64;
    let mut previous: Option<&leosop::code5::RealFrame> = None;

    for frame in &file.frames {
        let directory = leosop::code5::hex::decode(&frame.directory_hex).unwrap();
        assert!(directory_crc_ok(&directory), "{}", frame.id);
        let (_, message) = parse_frame(frame).unwrap();
        assert_eq!(message.satellite_id, frame.sat_id);
        assert_eq!(message.gps_second, frame.gps_second);
        assert_eq!(message.gps_nano, frame.gps_nano);

        for axis in 0..3 {
            max_pos = max_pos.max((message.ecef_m[axis] - frame.ecef_m[axis]).abs());
            max_vel =
                max_vel.max((message.velocity_mps[axis] - frame.velocity_mps[axis]).abs() as f64);
        }
        let (lat, lon, alt) = satellite_geodetic(frame);
        max_lat = max_lat.max((lat - frame.lat_deg).abs());
        max_lon = max_lon.max((lon - frame.lon_deg).abs());
        max_alt = max_alt.max((alt - frame.alt_m).abs());

        if let Some(ground) = message.ground_ecef_m {
            let (glat, glon, galt) =
                leosop::core::coordinates::ecef_to_geodetic(ground[0], ground[1], ground[2]);
            assert!(
                (glat - frame.ground_lat_deg).abs() < 2e-6,
                "{} ground lat",
                frame.id
            );
            assert!(
                (glon - frame.ground_lon_deg).abs() < 2e-6,
                "{} ground lon",
                frame.id
            );
            assert!(galt.abs() < 1.0, "{} ground alt {}", frame.id, galt);
        }

        if let Some(prev) = previous {
            if prev.sat_id == frame.sat_id {
                let dt = (frame.gps_second as f64 - prev.gps_second as f64)
                    + (frame.gps_nano as f64 - prev.gps_nano as f64) * 1e-9;
                for axis in 0..3 {
                    let dr = frame.ecef_m[axis] - prev.ecef_m[axis];
                    let v =
                        0.5 * (frame.velocity_mps[axis] as f64 + prev.velocity_mps[axis] as f64);
                    let residual = (dr - v * dt).abs();
                    assert!(
                        residual < 0.05,
                        "{} axis {} residual {}",
                        frame.id,
                        axis,
                        residual
                    );
                }
            }
        }
        previous = Some(frame);
    }

    println!(
        "frames={} codewords=110 max_pos={:.6} m max_vel={:.6} m/s max_lat={:.9} deg max_lon={:.9} deg max_alt={:.6} m",
        file.frames.len(), max_pos, max_vel, max_lat, max_lon, max_alt
    );
    assert!(max_pos < 1e-6);
    assert!(max_vel < 1e-4);
    assert!(max_lat < 1e-6);
    assert!(max_lon < 1e-6);
    assert!(max_alt < 0.01);
}
