//! Qin SSS reference (1024 complex values) and the 480 MS/s OFDM grid.

use anyhow::Result;
use num_complex::Complex;
use serde::Deserialize;

const SSS_JSON: &str = include_str!("../../data/receiver/sss_reference_qin.json");

#[derive(Deserialize)]
struct SssFile {
    nonzero: Vec<(usize, f64, f64)>,
}

pub fn sss_reference() -> Result<Vec<Complex<f64>>> {
    let file: SssFile = serde_json::from_str(SSS_JSON)?;
    let mut values = vec![Complex::new(0.0, 0.0); 1024];
    for (index, re, im) in file.nonzero {
        values[index] = Complex::new(re, im);
    }
    Ok(values)
}
