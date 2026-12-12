//! PN15 additive scrambler used per 1024-bit Code 5 word.
//!
//! Initial state 0x6FC0, low bit first; s[n] = s[n-14] XOR s[n-15]. The
//! workbook describes an octet-bit-reversed application, so each byte is
//! reversed before the LSB-first XOR and reversed back afterwards.

pub const WORD_BITS: usize = 1024;
pub const INIT: u16 = 0x6FC0;

pub fn sequence(bits: usize) -> Vec<u8> {
    let mut register = INIT;
    let mut out = Vec::with_capacity(bits);
    for _ in 0..bits {
        out.push((register & 1) as u8);
        let feedback = ((register >> 1) ^ register) & 1;
        register = (register >> 1) | (feedback << 14);
    }
    out
}

pub fn apply_word(bytes: &mut [u8; 128]) {
    let pn = sequence(WORD_BITS);
    for (byte_index, byte) in bytes.iter_mut().enumerate() {
        let reversed = byte.reverse_bits();
        let mut scrambled = 0u8;
        for bit in 0..8 {
            let index = byte_index * 8 + bit;
            let value = ((reversed >> bit) & 1) ^ pn[index];
            scrambled |= value << bit;
        }
        *byte = scrambled.reverse_bits();
    }
}

pub fn scramble_word(bytes: &[u8; 128]) -> [u8; 128] {
    let mut output = *bytes;
    apply_word(&mut output);
    output
}

pub fn descramble_word(bytes: &[u8; 128]) -> [u8; 128] {
    let mut output = *bytes;
    apply_word(&mut output);
    output
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pn15_is_self_inverse() {
        let mut block = [0u8; 128];
        for (index, byte) in block.iter_mut().enumerate() {
            *byte = (index as u8).wrapping_mul(37).wrapping_add(11);
        }
        let original = block;
        let scrambled = scramble_word(&block);
        assert_ne!(scrambled, original);
        let restored = descramble_word(&scrambled);
        assert_eq!(restored, original);
        let sequence = sequence(1024);
        assert_eq!(sequence.len(), 1024);
        assert!(sequence.iter().all(|bit| *bit <= 1));
    }
}
