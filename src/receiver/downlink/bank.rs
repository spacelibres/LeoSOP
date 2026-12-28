//! A resource-domain loopback, not an over-the-air Starlink waveform.
//! Two complex IF blocks carry 256 equalized H1/data symbols per active
//! channel. Orthogonal rectangular bins, coherent phase, no interpolator.
use super::{ChannelFrame, Frame, Sample};
use crate::receiver::frontend::decode_pdu;
use num_complex::Complex64 as C;
use rand::{rngs::StdRng, SeedableRng};
use rand_distr::{Distribution, StandardNormal};
use rustfft::{Fft, FftPlanner};
use std::sync::Arc;

pub const N: usize = 2048;
pub const STEP: f64 = 1.2;
pub const LOW: f64 = 228.8;
pub const FIRST: usize = 191; // ceil(228.8/1.2)
pub const END: usize = 1858; // ceil(2228.8/1.2)
pub const WIDTH: usize = 200;

pub fn center(i: usize) -> f64 {
    LOW + 125. + 250. * i as f64
}
pub fn slot(i: usize) -> std::ops::Range<usize> {
    let a = ((center(i) - 120.) / STEP).ceil() as usize;
    a..a + WIDTH
}

pub struct Bank {
    fft: Arc<dyn Fft<f64>>,
    ifft: Arc<dyn Fft<f64>>,
}
impl Bank {
    pub fn new() -> Self {
        let mut p = FftPlanner::new();
        Self {
            fft: p.plan_fft_forward(N),
            ifft: p.plan_fft_inverse(N),
        }
    }

    fn read(&self, iq: &mut [C], power: &mut [f64], weight: f64) {
        self.fft.process(iq);
        for (z, p) in iq.iter_mut().zip(power) {
            *z /= N as f64;
            *p += weight * z.norm_sqr();
        }
    }

    pub fn raw(&self, bytes: &[u8], ms: i32) -> Sample {
        let mut iq: Vec<_> = bytes
            .chunks_exact(4)
            .map(|b| {
                C::new(
                    i16::from_le_bytes([b[0], b[1]]) as f64,
                    i16::from_le_bytes([b[2], b[3]]) as f64,
                ) / 32768.
            })
            .collect();
        let mut power = vec![0.; N];
        self.read(&mut iq, &mut power, 1.);
        measured(ms, power)
    }

    pub fn mix(&self, ms: i32, active: [Option<(usize, &Frame)>; 8], weak: u8) -> Sample {
        let mut rng = StdRng::seed_from_u64(0x1e050000_u64.wrapping_add_signed(i64::from(ms)));
        let mut power = vec![0.; N];
        let mut received = [[C::default(); 256]; 8];
        let mut iq = vec![C::default(); N];
        for block in 0..2 {
            for z in &mut iq {
                let a: f64 = StandardNormal.sample(&mut rng);
                let b: f64 = StandardNormal.sample(&mut rng);
                *z = C::new(a, b) * 7.0e-6;
            }
            for (i, source) in active.iter().enumerate() {
                if let Some((_, f)) = source {
                    for (j, k) in slot(i).enumerate() {
                        let n = (block * WIDTH + j) % 256;
                        iq[k] += f.points[n] * gain(i, weak);
                    }
                }
            }
            self.ifft.process(&mut iq);
            for z in &mut iq {
                let adc = |x: f64| (x * 32768.).round() as i16 as f64 / 32768.;
                *z = C::new(adc(z.re), adc(z.im));
            }
            self.read(&mut iq, &mut power, 0.5);
            for (i, bins) in received.iter_mut().enumerate() {
                // Nominal calibration only. The analyzer does not get the
                // injected attenuation mask or the list of occupied slots.
                for (j, k) in slot(i).enumerate().take(256 - block * WIDTH) {
                    bins[block * WIDTH + j] = iq[k] / gain(i, 0);
                }
            }
        }
        let mut s = measured(ms, power);
        for (i, source) in active.into_iter().enumerate() {
            let channel = &mut s.channels[i];
            let triggered = channel.power.unwrap() > -65.;
            let header = triggered.then(|| decode_pdu(&received[i], 0, "h1"));
            // Compare to the scheduled archive only after detection. Never
            // attribute a state solely from the (non-unique) decoded H1.
            channel.tested = triggered || source.is_some();
            channel.missed = !triggered && source.is_some();
            if let (Some(Ok(h)), Some((index, frame))) = (header, source) {
                if matches_record(&h, frame) {
                    channel.hit = Some((index, Box::new(received[i])));
                }
            }
        }
        s
    }
}
fn gain(i: usize, weak: u8) -> f64 {
    if weak & (1 << i) != 0 {
        0.000003
    } else {
        0.00072 - 0.000035 * (i % 4) as f64
    }
}

pub(super) fn header_matches(z: &[C], frame: &Frame) -> bool {
    decode_pdu(z, 0, "h1").is_ok_and(|h| matches_record(&h, frame))
}
fn matches_record(h: &super::super::frontend::PduResult, frame: &Frame) -> bool {
    h.header.crc_ok
        && h.header.mcs == 5
        && h.words == frame.meta.words
        && u32::from(h.header.quantity) == frame.meta.cw
}

fn db(x: f64) -> f32 {
    (10. * x.max(1e-15).log10()) as f32
}
fn measured(ms: i32, p: Vec<f64>) -> Sample {
    let channels = std::array::from_fn(|i| ChannelFrame {
        power: Some(db(p[slot(i)].iter().sum())),
        ..Default::default()
    });
    Sample {
        ms,
        channels,
        spectrum: p[FIRST..END].iter().map(|&x| db(x)).collect(),
    }
}
