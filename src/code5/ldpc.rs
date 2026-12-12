//! MCS-5 QC-LDPC code from the 2025-02-23 workbook.
//!
//! Base matrix: 8 block rows x 16 block columns, lift Z=128, six edges per
//! block row. The workbook lists the exact (block column, cyclic shift) pairs.

pub const Z: usize = 128;
pub const BLOCK_ROWS: usize = 8;
pub const BLOCK_COLS: usize = 16;
pub const N: usize = BLOCK_COLS * Z;
pub const M: usize = BLOCK_ROWS * Z;

const BASE: [[(usize, usize); 6]; BLOCK_ROWS] = [
    [(0, 13), (6, 63), (7, 42), (8, 0), (9, 43), (12, 13)],
    [(3, 34), (5, 98), (6, 127), (8, 0), (11, 5), (15, 34)],
    [(1, 69), (4, 69), (7, 116), (9, 0), (10, 43), (13, 69)],
    [(2, 127), (4, 30), (5, 121), (10, 0), (11, 68), (14, 127)],
    [(0, 0), (4, 0), (8, 0), (12, 103), (13, 105), (14, 0)],
    [(1, 0), (5, 0), (9, 0), (13, 53), (14, 74), (15, 45)],
    [(2, 0), (6, 0), (10, 0), (12, 89), (14, 8), (15, 119)],
    [(3, 0), (7, 0), (11, 0), (12, 97), (13, 112), (15, 35)],
];

#[derive(Debug, Clone)]
pub struct LdpcCode {
    /// Variable indices for each of the 1024 checks.
    pub checks: Vec<[usize; 6]>,
    /// Edge indices incident on each variable.
    pub var_edges: Vec<Vec<usize>>,
}

impl LdpcCode {
    pub fn mcs5() -> Self {
        let mut checks = Vec::with_capacity(M);
        for block_row in 0..BLOCK_ROWS {
            for lift_row in 0..Z {
                let mut row = [0usize; 6];
                for (edge, &(block_col, shift)) in BASE[block_row].iter().enumerate() {
                    let column = block_col * Z + (lift_row + shift) % Z;
                    row[edge] = column;
                }
                checks.push(row);
            }
        }
        let mut var_edges = vec![Vec::new(); N];
        let mut edge = 0usize;
        for (check_index, check) in checks.iter().enumerate() {
            for &variable in check {
                var_edges[variable].push(edge);
                edge += 1;
                let _ = check_index;
            }
        }
        Self { checks, var_edges }
    }

    pub fn edge_count(&self) -> usize {
        self.checks.len() * 6
    }

    pub fn unsatisfied(&self, bits: &[u8]) -> usize {
        self.checks
            .iter()
            .filter(|check| check.iter().map(|&variable| bits[variable] & 1).sum::<u8>() % 2 != 0)
            .count()
    }

    /// Normalized min-sum decoder. LLR positive means bit 0.
    pub fn decode_min_sum(&self, llr: &[f64], max_iterations: usize, alpha: f64) -> Vec<u8> {
        assert_eq!(llr.len(), N);
        let edges = self.edge_count();
        let mut v2c = vec![0.0f64; edges];
        let mut c2v = vec![0.0f64; edges];
        let mut edge_index = 0usize;
        for check in &self.checks {
            for &variable in check {
                v2c[edge_index] = llr[variable];
                edge_index += 1;
            }
        }

        let mut hard = vec![0u8; N];
        for _iteration in 0..max_iterations {
            let mut check_base = 0usize;
            for _check in &self.checks {
                let mut min1 = f64::INFINITY;
                let mut min2 = f64::INFINITY;
                let mut sign_product = 1.0f64;
                for offset in 0..6 {
                    let value = v2c[check_base + offset];
                    let magnitude = value.abs();
                    if value < 0.0 {
                        sign_product = -sign_product;
                    }
                    if magnitude < min1 {
                        min2 = min1;
                        min1 = magnitude;
                    } else if magnitude < min2 {
                        min2 = magnitude;
                    }
                }
                for offset in 0..6 {
                    let value = v2c[check_base + offset];
                    let sign = if value < 0.0 { -1.0 } else { 1.0 };
                    let own_magnitude = value.abs();
                    let other_min = if (own_magnitude - min1).abs() < 1e-12 {
                        min2
                    } else {
                        min1
                    };
                    c2v[check_base + offset] = alpha * sign_product * sign * other_min;
                }
                check_base += 6;
            }

            let mut total = llr.to_vec();
            for variable in 0..N {
                for &edge in &self.var_edges[variable] {
                    total[variable] += c2v[edge];
                }
                hard[variable] = if total[variable] < 0.0 { 1 } else { 0 };
            }
            if self.unsatisfied(&hard) == 0 {
                return hard;
            }
            for variable in 0..N {
                for &edge in &self.var_edges[variable] {
                    v2c[edge] = total[variable] - c2v[edge];
                }
            }
        }
        hard
    }

    /// Systematic encoder: first 1024 bits are information, last 1024 parity.
    /// Returns None if the parity block is singular.
    pub fn encode(&self, information: &[u8]) -> Option<Vec<u8>> {
        assert_eq!(information.len(), N / 2);
        const WORDS: usize = 17; // 16 data words + one RHS word
        let mut matrix = vec![[0u64; WORDS]; M];

        for (row_index, check) in self.checks.iter().enumerate() {
            let mut row = [0u64; WORDS];
            let mut rhs = 0u64;
            for &variable in check {
                if variable < N / 2 {
                    if information[variable] & 1 != 0 {
                        rhs ^= 1;
                    }
                } else {
                    let column = variable - N / 2;
                    row[column / 64] |= 1u64 << (column % 64);
                }
            }
            row[16] = rhs;
            matrix[row_index] = row;
        }

        let mut pivot_of_column = vec![None; N / 2];
        let mut pivot_row = 0usize;
        for column in 0..N / 2 {
            let word = column / 64;
            let mask = 1u64 << (column % 64);
            let mut found = None;
            for row in pivot_row..M {
                if matrix[row][word] & mask != 0 {
                    found = Some(row);
                    break;
                }
            }
            let Some(found) = found else {
                continue;
            };
            matrix.swap(pivot_row, found);
            for row in 0..M {
                if row != pivot_row && matrix[row][word] & mask != 0 {
                    for word_index in 0..WORDS {
                        matrix[row][word_index] ^= matrix[pivot_row][word_index];
                    }
                }
            }
            pivot_of_column[column] = Some(pivot_row);
            pivot_row += 1;
            if pivot_row == M {
                break;
            }
        }
        if pivot_row != N / 2 {
            return None;
        }

        let mut parity = vec![0u8; N / 2];
        for column in 0..N / 2 {
            let row = pivot_of_column[column]?;
            parity[column] = (matrix[row][16] & 1) as u8;
        }
        let mut codeword = vec![0u8; N];
        codeword[..N / 2].copy_from_slice(information);
        codeword[N / 2..].copy_from_slice(&parity);
        Some(codeword)
    }
}
