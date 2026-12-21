//! Rebuild the 72 browser tiles from the pinned NOAA ETOPO 2022 60s GeoTIFFs.
use anyhow::{ensure, Result};
use leosop::core::relief::{encode, filename, COLS, ROWS, SIDE};
use sha2::{Digest, Sha256};
use std::{
    fs::{self, File},
    io::{self, BufReader, Seek},
    path::Path,
};
use tiff::decoder::{Decoder, DecodingResult, Limits};

const W: usize = COLS * SIDE;
const H: usize = ROWS * SIDE;

fn medians(name: &str, sha: &str) -> Result<Vec<f32>> {
    let mut file = File::open(format!("target/relief/{name}.tif"))?;
    let mut digest = Sha256::new();
    io::copy(&mut file, &mut digest)?;
    ensure!(
        format!("{:x}", digest.finalize()) == sha,
        "Unexpected NOAA file {name}"
    );
    file.rewind()?;
    let mut limits = Limits::default();
    limits.decoding_buffer_size = 25 * W * H * 4;
    let mut decoder = Decoder::new(BufReader::new(file))?.with_limits(limits);
    ensure!(
        decoder.dimensions()? == ((W * 5) as u32, (H * 5) as u32),
        "Invalid dimensions"
    );
    let DecodingResult::F32(data) = decoder.read_image()? else {
        anyhow::bail!("Expected float32")
    };
    ensure!(
        data.len() == 25 * W * H && data.iter().all(|z| (-12000.0..=10000.0).contains(z)),
        "Missing relief data"
    );
    let mut out = Vec::with_capacity(W * H);
    for rows in data.chunks_exact(W * 25) {
        for x in (0..5 * W).step_by(5) {
            let mut block = [0_f32; 25];
            for (dst, row) in block.chunks_exact_mut(5).zip(rows.chunks_exact(W * 5)) {
                dst.copy_from_slice(&row[x..x + 5]);
            }
            block.select_nth_unstable_by(12, f32::total_cmp);
            out.push(block[12]);
        }
    }
    Ok(out)
}

fn main() -> Result<()> {
    let check = match std::env::args().nth(1).as_deref() {
        None => false,
        Some("--check") => true,
        _ => anyhow::bail!("Expected --check or no arguments"),
    };
    let surface = medians(
        "surface_elev",
        "9d27d4b8ea8e76977e2988bca667d7c8fa68b927355feffcddd6b4875a7fd08e",
    )?;
    let geoid = medians(
        "geoid",
        "7e93f8f14a0030207228af68be37b27d7f8cdfb5ab71fe1393e121fc45adfa3f",
    )?;
    let dir = Path::new("web/data/relief");
    if !check {
        fs::create_dir_all(dir)?;
    }
    for r in 0..ROWS {
        for c in 0..COLS {
            let path = dir.join(filename(r, c));
            let mut tile = Vec::with_capacity(SIDE * SIDE * 2);
            for y in r * SIDE..(r + 1) * SIDE {
                for x in c * SIDE..(c + 1) * SIDE {
                    let i = y * W + x;
                    tile.extend(encode(surface[i], geoid[i]).to_le_bytes());
                }
            }
            if check {
                ensure!(
                    fs::read(&path)? == tile,
                    "Tile mismatch: {}",
                    path.display()
                );
            } else {
                fs::write(path, tile)?;
            }
        }
    }
    println!("Processed {} ETOPO tiles (check={check})", ROWS * COLS);
    Ok(())
}
