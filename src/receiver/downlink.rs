//! Frequency-division receiver monitor. File time, synthetic time and state tags
//! are distinct. A replayed message is never treated as a simultaneous range.
#[cfg(feature = "recordings")]
pub mod pack;

use serde::{Deserialize, Serialize};

#[derive(Serialize, Deserialize)]
struct Record {
    toa_s: f64,
    sinr_db: Option<f64>,
    satellite: u16,
    gps_second: u32,
    gps_nano: u32,
    xyz: [f64; 3],
    velocity: [f32; 3],
    words: [u32; 2],
    cw: u32,
}

const QIN: usize = 1009;
const LEGACY: usize = 17;
const MAGIC: &[u8; 8] = b"LEODLK01";

mod bank;
mod pair;
use crate::core::coordinates::ecef_to_geodetic;
use anyhow::{ensure, Result};
use bank::{Bank, N};
use num_complex::Complex64;
use std::io::{Cursor, Read};

const PACK: &[u8] = include_bytes!("../../data/downlink.bin");
const LAST_MS: i32 = 31868;
const STEP_MS: i32 = 100;
type Points = [Complex64; 256];
struct Frame {
    meta: Record,
    points: Points,
    soft: Vec<f32>,
}
fn archive() -> Result<Vec<Frame>> {
    let mut input = Cursor::new(PACK);
    let mut magic = [0; 8];
    input.read_exact(&mut magic)?;
    ensure!(&magic == MAGIC, "invalid recording format");
    let mut frames = Vec::new();
    let mut last = 0.;
    for i in 0..QIN + LEGACY {
        if i == QIN {
            last = 0.;
        }
        let mut len = [0; 2];
        input.read_exact(&mut len)?;
        let mut bytes = vec![0; u16::from_le_bytes(len) as usize];
        input.read_exact(&mut bytes)?;
        let meta: Record = serde_json::from_slice(&bytes)?;
        ensure!(
            meta.toa_s > last
                && meta.gps_nano < 1_000_000_000
                && meta.satellite == if i < QIN { 31848 } else { 2472 }
                && meta.sinr_db.is_some() == (i < QIN),
            "invalid recording row"
        );
        last = meta.toa_s;
        let mut pts = [0; 512];
        input.read_exact(&mut pts)?;
        let points = std::array::from_fn(|i| {
            Complex64::new(pts[i * 2] as i8 as f64, pts[i * 2 + 1] as i8 as f64) / 64.
        });
        let mut soft = vec![0; if i < QIN { 1024 } else { 0 }];
        input.read_exact(&mut soft)?;
        frames.push(Frame {
            meta,
            points,
            soft: soft.into_iter().map(|b| b as i8 as f32 / 4.).collect(),
        });
    }
    ensure!(
        input.position() == PACK.len() as u64,
        "trailing observation"
    );
    Ok(frames)
}

#[derive(Default)]
struct ChannelFrame {
    power: Option<f32>,
    tested: bool,
    missed: bool,
    hit: Option<(usize, Box<Points>)>,
}
struct Sample {
    ms: i32,
    channels: [ChannelFrame; 8],
    spectrum: Vec<f32>,
}

#[derive(Copy, Clone, Debug, Serialize, Deserialize, PartialEq)]
#[cfg_attr(feature = "mcp", derive(schemars::JsonSchema))]
#[serde(rename_all = "snake_case")]
pub enum Mode {
    Video,
    All,
    Qin,
    Local,
}

#[derive(Serialize)]
pub struct Broadcast {
    pub source: &'static str,
    pub index: usize,
    pub toa_s: f64,
    pub sinr_db: Option<f64>,
    pub satellite: u16,
    pub gps: String,
    pub xyz: [f64; 3],
    pub velocity: [f32; 3],
    pub subpoint: [f64; 3],
    pub video_beam: [f64; 2],
    pub video_region: &'static str,
    pub cw: u32,
    pub pair: pair::Pair,
}
#[derive(Serialize)]
pub struct ChannelView {
    pub channel: usize,
    pub if_mhz: f64,
    pub rf_mhz: f64,
    pub level: Option<f32>,
    pub history: Vec<[f32; 2]>,
    pub points: Vec<[f32; 2]>,
    pub tested: usize,
    pub missed: usize,
    pub rejected: usize,
    pub accepted: usize,
    pub last: Option<Broadcast>,
    pub age_ms: Option<i32>,
    pub live: bool,
}

#[derive(Serialize)]
pub struct View {
    pub mode: Mode,
    pub elapsed_ms: i32,
    pub duration_ms: i32,
    pub snapshot_ms: i32,
    pub snapshots: usize,
    pub first_snapshot: usize,
    pub last_snapshot: usize,
    pub channels: Vec<ChannelView>,
    pub fft_start_mhz: f64,
    pub fft_step_mhz: f64,
    pub spectrum: Vec<f32>,
    pub peak: Vec<f32>,
    pub live: usize,
    pub selected: usize,
    pub tested: usize,
    pub missed: usize,
    pub accepted: usize,
    pub rejected: usize,
    pub synchronized_field_pair: bool,
    pub receiver_fix: Option<[f64; 3]>,
}

pub struct Monitor {
    mode: Mode,
    frames: Vec<Frame>,
    samples: Vec<Sample>,
    duration: i32,
}

// Pre-roll includes the initial history shown on the monitor. Only the
// mixed modes use this scheduler. Negative times never change a GPS tag.
fn injection(mode: Mode, i: usize, ms: i32) -> Option<usize> {
    let n = ((ms + 60_000) / STEP_MS) as usize + i * 71;
    match (mode, i, ms) {
        (Mode::All, _, _) => Some(if i % 2 == 0 {
            n % QIN
        } else {
            QIN + n % LEGACY
        }),
        (Mode::Video, 1 | 3 | 6, -22_000..-7_000) => Some(QIN + n % LEGACY),
        // Source-frame cues transcribed from the supplied clip. Cycle the
        // seven complete exemplar frames (250–256), beginning at #254 at T=0.
        (Mode::Video, 4, -4_000..11_000) => Some(249 + ((ms / STEP_MS + 4).rem_euclid(7)) as usize),
        (Mode::Video, 5, 11_000..26_000) => {
            Some(249 + (((ms - 11_000) / STEP_MS + 3) % 7) as usize)
        }
        (Mode::Video, 7, -4_000..11_000) => {
            Some(QIN + ((ms / STEP_MS + 10).rem_euclid(LEGACY as i32)) as usize)
        }
        (Mode::Video, 0 | 2, 11_000..26_000) => Some(QIN + n % LEGACY),
        _ => None,
    }
}

impl Monitor {
    pub fn new(mode: Mode, weak: u8) -> Result<Self> {
        ensure!(mode != Mode::Local, "supply local data");
        let frames = archive()?;
        let mut samples = Vec::new();
        let mut duration = LAST_MS;
        if mode == Mode::Qin {
            ensure!(weak == 0, "attenuation is for mixed IF only");
            for (i, f) in frames[..QIN].iter().enumerate() {
                // Round upwards. Never present a future frame at the cursor.
                let ms = ((f.meta.toa_s - frames[0].meta.toa_s) * 1000.).ceil() as i32;
                let mut channels: [ChannelFrame; 8] = Default::default();
                channels[5] = ChannelFrame {
                    power: f.meta.sinr_db.map(|s| s as f32),
                    tested: true,
                    missed: false,
                    hit: bank::header_matches(&f.points, f).then(|| (i, Box::new(f.points))),
                };
                samples.push(Sample {
                    ms,
                    channels,
                    spectrum: f.soft.clone(),
                });
                duration = ms;
            }
        } else {
            let bank = Bank::new();
            let start = if mode == Mode::All { 0 } else { -60_000 };
            for ms in (start..=LAST_MS).step_by(STEP_MS as usize) {
                let active =
                    std::array::from_fn(|i| injection(mode, i, ms).map(|idx| (idx, &frames[idx])));
                samples.push(bank.mix(ms, active, weak));
            }
        }
        Ok(Self {
            mode,
            frames,
            samples,
            duration,
        })
    }

    /// Independent 2048-sample complex IF snapshots at a supplied cadence.
    /// No PSS, satellite or broadcast is imputed from RF power.
    pub fn local(bytes: &[u8], cadence_ms: i32) -> Result<Self> {
        const BLOCK: usize = 4 * N;
        ensure!(
            bytes.len() % BLOCK == 0
                && (1..=600).contains(&(bytes.len() / BLOCK))
                && (1..=1000).contains(&cadence_ms),
            "need 1–600 complete CI16LE blocks of 8192 bytes and 1–1000 ms spacing"
        );
        let bank = Bank::new();
        let samples: Vec<_> = bytes
            .chunks_exact(BLOCK)
            .enumerate()
            .map(|(i, b)| bank.raw(b, i as i32 * cadence_ms))
            .collect();
        Ok(Self {
            mode: Mode::Local,
            frames: vec![],
            duration: samples.last().unwrap().ms,
            samples,
        })
    }

    pub fn duration_ms(&self) -> i32 {
        self.duration
    }

    pub fn view(
        &self,
        ms: i32,
        baseline_m: f64,
        skew_ns: f64,
        turns: i32,
        plots: bool,
    ) -> Result<View> {
        let count = self.samples.partition_point(|s| s.ms <= ms);
        self.read_cursor(ms, count, baseline_m, skew_ns, turns, plots)
    }

    /// One-based absolute snapshot index, also when two arrivals share
    /// one display millisecond. Pre-roll contributes history only.
    pub fn snapshot(
        &self,
        index: usize,
        baseline_m: f64,
        skew_ns: f64,
        turns: i32,
        plots: bool,
    ) -> Result<View> {
        ensure!(
            (1..=self.samples.len()).contains(&index),
            "snapshot outside recording"
        );
        self.read_cursor(
            self.samples[index - 1].ms,
            index,
            baseline_m,
            skew_ns,
            turns,
            plots,
        )
    }

    fn read_cursor(
        &self,
        ms: i32,
        count: usize,
        baseline_m: f64,
        skew_ns: f64,
        turns: i32,
        plots: bool,
    ) -> Result<View> {
        ensure!(
            (0..=self.duration).contains(&ms)
                && (0.0..=100_000.).contains(&baseline_m)
                && (-1000.0..=1000.).contains(&skew_ns)
                && (-10..=10).contains(&turns),
            "invalid replay time, baseline, clock or turn offset"
        );
        let past = &self.samples[..count];
        let now = past.last().unwrap();
        let qin = self.mode == Mode::Qin;
        let mut channels = Vec::with_capacity(8);
        let mut live = Vec::new();
        let mut seen = Vec::new();
        for i in 0..8 {
            let mut row = ChannelView {
                channel: i + 1,
                if_mhz: bank::center(i),
                rf_mhz: 10825. + 250. * i as f64 + 0.1171875,
                level: now.channels[i].power,
                history: Vec::new(),
                points: Vec::new(),
                tested: 0,
                missed: 0,
                rejected: 0,
                accepted: 0,
                last: None,
                age_ms: None,
                live: false,
            };
            let mut latest = None;
            for s in past {
                let c = &s.channels[i];
                if plots && ms - s.ms <= 60_000 {
                    if let Some(v) = c.power {
                        row.history.push([(s.ms - ms) as f32, v]);
                    }
                }
                if c.tested {
                    row.tested += 1;
                }
                row.missed += usize::from(c.missed);
                if let Some((idx, pts)) = &c.hit {
                    latest = Some((*idx, pts, s.ms));
                    row.accepted += 1;
                }
            }
            row.rejected = row.tested - row.accepted - row.missed;
            if let Some((idx, pts, time)) = latest {
                let m = &self.frames[idx].meta;
                let (lat, lon, h) = ecef_to_geodetic(m.xyz[0], m.xyz[1], m.xyz[2]);
                // Transcribed labels are scenario inputs, never parsed ground truth.
                let (beam, region) = if idx < QIN {
                    ([30.281491, -97.623993], "United States of America")
                } else {
                    ([50.292173, 35.857573], "Ukraine")
                };
                row.last = Some(Broadcast {
                    source: if idx < QIN { "Qin" } else { "Legacy" },
                    index: if idx < QIN { idx + 1 } else { idx - QIN + 1 },
                    toa_s: m.toa_s,
                    sinr_db: m.sinr_db,
                    satellite: m.satellite,
                    gps: format!("{}.{:09}", m.gps_second, m.gps_nano),
                    xyz: m.xyz,
                    velocity: m.velocity,
                    subpoint: [lat, lon, h / 1000.],
                    video_beam: beam,
                    video_region: region,
                    cw: m.cw,
                    pair: pair::simulate(m, i + 1, row.rf_mhz, beam, baseline_m, skew_ns, turns)?,
                });
                row.age_ms = Some(ms - time);
                row.live = ms - time < if qin { 250 } else { STEP_MS };
                seen.push(i + 1);
                if row.live {
                    live.push(i + 1);
                }
                if plots {
                    row.points = pts.iter().map(|v| [v.re as f32, v.im as f32]).collect();
                }
            }
            channels.push(row);
        }
        let pool = if live.is_empty() { &seen } else { &live };
        let cue = match ms {
            0..11_000 => [5, 8][ms as usize / 1650 % 2],
            11_000..26_000 => [1, 3, 6][(ms as usize - 11_000) / 1650 % 3],
            _ => 1 + (ms as usize - 26_000) / 1000,
        };
        let selected = if self.mode == Mode::Video && pool.contains(&cue) {
            cue
        } else if pool.is_empty() {
            1
        } else {
            pool[(ms as usize / 2500) % pool.len()]
        };
        let mut peak = vec![];
        if plots {
            peak = now.spectrum.clone();
            for s in past.iter().rev().skip(1).take_while(|s| ms - s.ms < 15_000) {
                for (p, v) in peak.iter_mut().zip(&s.spectrum) {
                    *p = p.max(*v);
                }
            }
        }
        let tested: usize = channels.iter().map(|c| c.tested).sum();
        let accepted: usize = channels.iter().map(|c| c.accepted).sum();
        let missed: usize = channels.iter().map(|c| c.missed).sum();
        Ok(View {
            mode: self.mode,
            elapsed_ms: ms,
            duration_ms: self.duration,
            snapshot_ms: now.ms,
            snapshots: past.len(),
            first_snapshot: self.samples.partition_point(|s| s.ms < 0) + 1,
            last_snapshot: self.samples.len(),
            fft_start_mhz: if qin {
                bank::center(5) - 120.
            } else {
                bank::FIRST as f64 * bank::STEP
            },
            fft_step_mhz: if qin { 240. / 1024. } else { bank::STEP },
            spectrum: if plots { now.spectrum.clone() } else { vec![] },
            peak,
            channels,
            live: live.len(),
            selected,
            tested,
            accepted,
            missed,
            rejected: tested - accepted - missed,
            synchronized_field_pair: false,
            receiver_fix: None,
        })
    }
}
