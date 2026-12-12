//! Rate-1/3, K=7 convolutional code used by the Code 5 H1/H2 headers.
//!
//! Generators are the published octal 155/123/137. The encoder appends six
//! zero tail bits; the decoder uses a 64-state soft Viterbi.

pub const INFO_BITS: usize = 32;
pub const TAIL_BITS: usize = 6;
pub const CODE_BITS: usize = (INFO_BITS + TAIL_BITS) * 3;
const STATES: usize = 64;
const GENERATORS: [u8; 3] = [0o155, 0o123, 0o137];

pub fn encode(bits: &[u8]) -> Vec<u8> {
    let mut state = 0u8;
    let mut out = Vec::with_capacity((bits.len() + TAIL_BITS) * 3);
    for &bit in bits.iter().chain(std::iter::repeat(&0u8).take(TAIL_BITS)) {
        let register = ((state << 1) | (bit & 1)) & 0x7F;
        for generator in GENERATORS {
            out.push((register & generator).count_ones() as u8 % 2);
        }
        state = register & 0x3F;
    }
    out
}

/// Soft Viterbi. LLR positive means bit 0.
pub fn decode(llr: &[f64], info_bits: usize) -> Vec<u8> {
    let steps = info_bits + TAIL_BITS;
    assert!(llr.len() >= steps * 3);
    let mut metrics = vec![f64::NEG_INFINITY; STATES];
    metrics[0] = 0.0;
    let mut history = vec![[0u8; STATES]; steps];

    for step in 0..steps {
        let mut next = vec![f64::NEG_INFINITY; STATES];
        let mut next_prev = [0u8; STATES];
        let mut next_bit = [0u8; STATES];
        for previous in 0..STATES {
            if !metrics[previous].is_finite() {
                continue;
            }
            for bit in 0..2u8 {
                let register = (((previous as u8) << 1) | bit) & 0x7F;
                let state = register & 0x3F;
                let mut score = metrics[previous];
                for (index, generator) in GENERATORS.iter().enumerate() {
                    let output = (register & generator).count_ones() as u8 % 2;
                    let value = llr[3 * step + index];
                    score += if output == 0 { value } else { -value };
                }
                if score > next[state as usize] {
                    next[state as usize] = score;
                    next_prev[state as usize] = previous as u8;
                    next_bit[state as usize] = bit;
                }
            }
        }
        for state in 0..STATES {
            history[step][state] = next_prev[state];
        }
        metrics = next;
    }

    let mut state = 0usize;
    let mut bits = vec![0u8; steps];
    for step in (0..steps).rev() {
        bits[step] = state as u8 & 1;
        state = history[step][state] as usize;
    }
    bits.truncate(info_bits);
    bits
}
