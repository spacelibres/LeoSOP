//! H1/H2 header field parser.
//!
//! The header is a rate-1/3 K=7 code. After Viterbi, the retained bits are
//! packed into 32-bit words (MSB first). The first word carries the block
//! count, descriptor count and the first MCS/quantity descriptor; the last
//! eight bits are the CRC-8.

use anyhow::{bail, Result};

use super::hex;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct HeaderFields {
    pub second_header_role: u8,
    pub blocks: u8,
    pub entry_count: u8,
    pub mcs: u8,
    pub quantity: u16,
    pub crc_ok: bool,
    pub words: Vec<u32>,
}

/// CRC-8 with polynomial/mask 0x4D and initial value 0xFF, MSB first.
pub fn crc8(bits: &[u8]) -> u8 {
    let mut register = 0xFFu8;
    for &bit in bits {
        let feedback = ((register >> 7) & 1) ^ (bit & 1);
        register = register.wrapping_shl(1);
        if feedback != 0 {
            register ^= 0x4D;
        }
    }
    register
}

fn little(bits: &[u8]) -> u32 {
    bits.iter().enumerate().fold(0u32, |value, (index, &bit)| {
        value | ((bit as u32 & 1) << index)
    })
}

fn bits_of_words(words: &[u32]) -> Vec<u8> {
    let mut bits = Vec::with_capacity(words.len() * 32);
    for word in words {
        for shift in (0..32).rev() {
            bits.push(((word >> shift) & 1) as u8);
        }
    }
    bits
}

/// Parse a hex header string such as 3048A020 000000AD.
pub fn parse_header(text: &str) -> Result<HeaderFields> {
    let bytes = hex::decode(text)?;
    if bytes.len() % 4 != 0 || bytes.len() < 8 {
        bail!(
            "header length {} is not a whole number of 32-bit words",
            bytes.len()
        );
    }
    let words: Vec<u32> = bytes
        .chunks_exact(4)
        .map(|chunk| u32::from_be_bytes([chunk[0], chunk[1], chunk[2], chunk[3]]))
        .collect();
    let bits = bits_of_words(&words);
    if bits.len() < 36 {
        bail!("header too short for the descriptor");
    }
    let second_header_role = bits[5];
    let blocks = little(&bits[8..11]) as u8;
    let entry_count = little(&bits[12..16]) as u8;
    let mcs = little(&bits[16..24]) as u8;
    let quantity = little(&bits[24..36]) as u16;
    let observed_crc = bits[bits.len() - 8..]
        .iter()
        .fold(0u8, |value, &bit| (value << 1) | (bit & 1));
    let crc_ok = crc8(&bits[..bits.len() - 8]) == observed_crc;
    Ok(HeaderFields {
        second_header_role,
        blocks,
        entry_count,
        mcs,
        quantity,
        crc_ok,
        words,
    })
}
