//! WGS84 station estimates from 5 arc-minute ETOPO tiles.
use anyhow::{ensure, Result};
use serde::Serialize;

pub const SIDE: usize = 360;
pub const ROWS: usize = 6;
pub const COLS: usize = 12;
const SEA_FLAG: i16 = 10_000;

#[derive(Debug, PartialEq, Serialize)]
pub struct Height {
    pub alt: i16,
    pub sea: bool,
}

pub fn encode(surface: f32, geoid: f32) -> i16 {
    let height = (surface.max(0.) + geoid).round_ties_even() as i16;
    if surface <= 0. {
        height - SEA_FLAG
    } else {
        height
    }
}

pub fn filename(row: usize, col: usize) -> String {
    format!("r{row}-c{col}.i16")
}

pub struct Cell {
    pub tile: String,
    offset: usize,
}

impl Cell {
    pub fn at(lat: f64, lon: f64) -> Result<Self> {
        ensure!(
            super::coordinates::valid_station(lat, lon, 0.),
            "Invalid coordinates"
        );
        // Pixel-is-area. Clamp the south pole and wrap +180 to -180.
        let y = (((90. - lat) * 12.).floor() as usize).min(ROWS * SIDE - 1);
        let x = ((180. + lon) * 12.).floor() as usize % (COLS * SIDE);
        Ok(Self {
            tile: filename(y / SIDE, x / SIDE),
            offset: 2 * ((y % SIDE) * SIDE + x % SIDE),
        })
    }

    pub fn read(&self, bytes: &[u8]) -> Result<Height> {
        ensure!(bytes.len() == 2 * SIDE * SIDE, "Invalid ETOPO tile length");
        let raw = i16::from_le_bytes([bytes[self.offset], bytes[self.offset + 1]]);
        let sea = raw < -SEA_FLAG / 2;
        let alt = if sea { raw + SEA_FLAG } else { raw };
        ensure!(
            (-150..=if sea { 150 } else { 9000 }).contains(&alt),
            "Invalid ETOPO sample"
        );
        Ok(Height { alt, sea })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{collections::BTreeSet, fs, path::Path};

    #[test]
    fn published_relief() -> Result<()> {
        let dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("web/data/relief");
        let mut names = BTreeSet::new();
        for lat in (-75..90).step_by(30) {
            for lon in (-165..180).step_by(30) {
                let cell = Cell::at(lat as f64, lon as f64)?;
                cell.read(&fs::read(dir.join(&cell.tile))?)?;
                names.insert(cell.tile);
            }
        }
        assert_eq!(names.len(), 72);
        for (lat, lon, alt, sea) in [
            (39.7392, -104.9903, 1608, false),
            (29.65, 91.1, 3678, false),
            (-33.87, 151.21, 45, false),
            (31.2304, 121.4737, 14, false),
            (0., 0., 17, true),
            (-90., -180., 2806, false),
            (90., 180., 15, true),
            (90., -180., 15, true),
        ] {
            let cell = Cell::at(lat, lon)?;
            assert_eq!(
                cell.read(&fs::read(dir.join(&cell.tile))?)?,
                Height { alt, sea }
            );
        }
        assert!(Cell::at(91., 0.).is_err());
        assert!(Cell::at(0., f64::NAN).is_err());
        assert!(Cell::at(0., 0.)?.read(&[0; 50]).is_err());
        assert_eq!(encode(-1., -20.), -10020);
        assert_eq!(encode(1., -20.), -19);
        Ok(())
    }
}
