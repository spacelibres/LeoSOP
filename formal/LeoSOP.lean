import Mathlib.Data.Real.Basic
import Mathlib.Tactic.Linarith
import Mathlib.Tactic.Ring
import Mathlib.Tactic.FieldSimp
import Mathlib.Tactic.Positivity
import Mathlib.Algebra.BigOperators.Ring
import Mathlib.Algebra.BigOperators.Order

open scoped BigOperators

namespace LeoSOP

/-- Finite weighted least squares. At orthogonality, every feasible
    perturbation satisfying the cross-term condition costs at least as much. -/
theorem weighted_minimum {ι : Type} (s : Finset ι) (w r d : ι → ℝ)
    (hw : ∀ i ∈ s, 0 ≤ w i) (orth : ∑ i in s, w i * r i * d i = 0) :
    ∑ i in s, w i * r i ^ 2 ≤ ∑ i in s, w i * (r i + d i) ^ 2 := by
  have expand : ∑ i in s, w i * (r i + d i)^2 =
      (∑ i in s, w i * r i^2) + 2 * (∑ i in s, w i * r i * d i) +
      ∑ i in s, w i * d i^2 := by
    rw [Finset.mul_sum, ← Finset.sum_add_distrib, ← Finset.sum_add_distrib]
    apply Finset.sum_congr rfl
    intro i _
    ring
  rw [expand, orth, mul_zero, add_zero]
  exact le_add_of_nonneg_right (Finset.sum_nonneg fun i hi => mul_nonneg (hw i hi) (sq_nonneg _))

/-- Scalar block elimination with positive pivot q and right hand side (u,v). -/
theorem schur_recover (a b q u v x : ℝ) (hq : 0 < q)
    (reduced : (a - b*b/q)*x = u - b*v/q) :
    a*x + b*((v-b*x)/q) = u ∧ b*x + q*((v-b*x)/q) = v := by
  have hn := ne_of_gt hq
  field_simp [hn] at reduced ⊢
  constructor <;> linarith

/-- The outlier branch of the radial Huber weight caps the whitened norm. -/
theorem huber_cap (z : ℝ) (hz : 3 < z) :
    0 < 3/z ∧ 3/z < 1 ∧ (3/z)*z = 3 := by
  have hp : 0 < z := by linarith
  exact ⟨by positivity, (div_lt_one hp).2 hz, by field_simp [ne_of_gt hp]⟩

/-- Project the integrated drift noise off its end-point increment. -/
theorem clock_innovation (qb qd t : ℝ) (hb : 0 ≤ qb) (hd : 0 < qd) (ht : 0 < t) :
    qd*t^2/2 - (t/2)*(qd*t) = 0 ∧
    qb*t + qd*t^3/3 - 2*(t/2)*(qd*t^2/2) + (t/2)^2*(qd*t) = qb*t + qd*t^3/12 ∧
    0 < qb*t + qd*t^3/12 := by
  exact ⟨by ring, by ring, by positivity⟩

/-- The Hermite quadrature equals the cubic's primitive difference. -/
theorem doppler_cubic (a b c d h : ℝ) :
    h*(a + (a+b*h+c*h^2+d*h^3))/2 +
      h^2*(b - (b+2*c*h+3*d*h^2))/12 =
      a*h + b*h^2/2 + c*h^3/3 + d*h^4/4 := by ring

/-- Observable geometric range minus satellite clock in metres has a null mode. -/
theorem range_clock_gauge (r clock c shift : ℝ) :
    (r + c*shift) - c*(clock + shift) = r - c*clock := by ring

/-- In a quadratic-plus-periodic clock model, change the reference epoch
    algebraically. s denotes the same sine value at the observation epoch. -/
theorem clock_rebase (a b c d s t h : ℝ) :
    (a+b*h+c*h^2) + (b+2*c*h)*(t-h) + c*(t-h)^2 + d*s =
    a + b*t + c*t^2 + d*s := by ring

/-- Cubic segment ends at the supplied position and velocity. -/
theorem hermite_endpoint (p q v w h : ℝ) (hh : h ≠ 0) :
    let a := (3*(q-p)/h-2*v-w)/h
    let b := (v+w-2*(q-p)/h)/(h*h)
    p+h*(v+h*(a+h*b)) = q ∧ v+h*(2*a+3*h*b) = w := by
  dsimp
  constructor <;> field_simp [hh] <;> ring

/-- A constant pre-lock integer is invisible to the increment test,
    including when the Doppler integral is nonzero. -/
theorem startup_integer_gauge (p q lam integral : ℝ) (k : ℤ) :
    (q + k*lam) - (p + k*lam) + integral = q - p + integral := by ring

/-- Two candidates separated by one wavelength or more cannot both fit
    a strict half-wavelength prediction bound. No guarantee at equality. -/
theorem phase_unique (x y prediction lam : ℝ)
    (gap : lam ≤ y-x) (hx : |x-prediction| < lam/2) :
    lam/2 < |y-prediction| := by
  have lower := (abs_lt.mp hx).1
  exact lt_of_lt_of_le (by linarith : lam/2 < y-prediction) (le_abs_self _)

/-- Integer-origin changes cancel only when the correction follows them. -/
theorem ambiguity_origin (phase lam : ℝ) (n k : ℤ) :
    ((phase + k) - ↑(n+k))*lam = (phase-n)*lam := by
  rw [Int.cast_add]
  ring

/-- The ratio test can pass for a fixed pair of scores even with an
    unmodelled common origin. This is only the positive-denominator branch. -/
theorem ratio_threshold (best second threshold : ℝ) (hb : 0 < best) :
    threshold ≤ second/best ↔ threshold*best ≤ second := le_div_iff hb

/-- Positive definite horizontal covariance yields nonnegative NEES. -/
theorem nees_nonnegative (ee nn en e n : ℝ) (he : 0 < ee) (hd : 0 < ee*nn-en^2) :
    0 ≤ (nn*e^2 - 2*en*e*n + ee*n^2)/(ee*nn-en^2) := by
  apply div_nonneg _ hd.le
  apply nonneg_of_mul_nonneg_left _ he
  have h : 0 ≤ (ee*n-en*e)^2 + (ee*nn-en^2)*e^2 :=
    add_nonneg (sq_nonneg _) (mul_nonneg hd.le (sq_nonneg _))
  nlinarith

/-- Squared-axis eigenvalues of the symmetric 2x2 block have product det. -/
theorem ellipse_product (ee nn en root : ℝ)
    (hr : root^2 = (ee-nn)^2 + (2*en)^2) :
    ((ee+nn+root)/2)*((ee+nn-root)/2) = ee*nn-en^2 := by nlinarith

/-- Wilson score inversion after clearing denominators, n positive. -/
theorem wilson_score (n k z p : ℝ) (hn : 0 < n) :
    (n*p-k)^2 ≤ n*z^2*p*(1-p) ↔
    n*((n+z^2)*p-(k+z^2/2))^2 ≤ z^2*(k*(n-k)+n*z^2/4) := by
  have hp : 0 < n+z^2 := by positivity
  rw [← mul_le_mul_left hp]
  constructor <;> intro h <;> linarith

/-- Dropping failed attempts inflates the success fraction. -/
theorem all_attempts (k solved attempted : ℝ) (hk : 0 ≤ k)
    (hs : 0 < solved) (ha : solved ≤ attempted) :
    k/attempted ≤ k/solved := div_le_div_of_nonneg_left hk hs ha

/-- Necessary metadata gate, not a statement that the metadata is true. -/
theorem capture_gate (total simultaneous : ℕ) (sync timing truth iq orbit calibrated : Prop)
    (ready : total ≥ simultaneous ∧ simultaneous ≥ 4 ∧ sync ∧ timing ∧ truth ∧
      iq ∧ orbit ∧ calibrated) :
    4 ≤ total ∧ sync ∧ truth ∧ calibrated := by
  obtain ⟨h1,h2,h3,_,h4,_,_,h5⟩ := ready
  exact ⟨le_trans h2 h1,h3,h4,h5⟩

/-- In-plane Earth rotation preserves squared distance. -/
theorem rotation_norm (x y s c : ℝ) (unit : s^2+c^2=1) :
    (x*c+y*s)^2+(y*c-x*s)^2 = x^2+y^2 := by
  calc
    _ = (x^2+y^2)*(s^2+c^2) := by ring
    _ = _ := by rw [unit,mul_one]

/-- Full ECEF to ENU transformation under two unit-circle hypotheses. -/
theorem enu_norm (x y z s c u v : ℝ) (lon : s^2+c^2=1) (lat : u^2+v^2=1) :
    (-s*x+c*y)^2+(-u*c*x-u*s*y+v*z)^2+(v*c*x+v*s*y+u*z)^2 = x^2+y^2+z^2 := by
  have h := rotation_norm (x*c+y*s) z u v lat
  linarith [rotation_norm x y s c lon]

/-- Ocean surface convention before geoid conversion, quantisation and tagging. -/
theorem relief_ocean (height geoid : ℝ) (sea : height ≤ 0) :
    max height 0 + geoid = geoid := by rw [max_eq_right sea, zero_add]

theorem doppler_inverse (rate freq light : ℝ) (hf : freq ≠ 0) (hc : light ≠ 0) :
    -(-freq*rate/light)*light/freq = rate := by
  field_simp [hf,hc]
  ring

/-- Four-sample equispaced Lagrange interpolation including the m to km scale. -/
theorem replay_cubic (a b c d u : ℝ) :
    let f := fun t : ℝ => a+b*t+c*t^2+d*t^3
    f 0 * (-(u-1)*(u-2)*(u-3)/6000) + f 1 * (u*(u-2)*(u-3)/2000) +
    f 2 * (-u*(u-1)*(u-3)/2000) + f 3 * (u*(u-1)*(u-2)/6000) =
      f u / 1000 := by
  dsimp
  ring

/-- Zonal J2 and central force have no axial torque. T is the common
    two-body factor, J and Z are the common J2 and latitude factors. -/
theorem zonal_torque (x y T J Z : ℝ) :
    x*(T*y+J*y*(Z-1))-y*(T*x+J*x*(Z-1)) = 0 := by ring

/-- Exact position and velocity step for the constant-acceleration case. -/
theorem rk4_constant (p v a h : ℝ) :
    p+(v+2*(v+a*h/2)+2*(v+a*h/2)+(v+a*h))*(h/6) = p+v*h+a*h^2/2 ∧
    v+(a+2*a+2*a+a)*(h/6) = v+a*h := by constructor <;> ring

theorem ionosphere_scaling (k tec f : ℝ) (hf : f ≠ 0) :
    4*(k*tec/((2*f)*(2*f))) = k*tec/(f*f) := by
  field_simp [hf]
  ring

/-- At zenith the normalised dry and wet mapping numerators equal
    their denominators. The split recombines for every dry fraction. -/
theorem zenith_delay (dry wet f z : ℝ) (hd : dry ≠ 0) (hw : wet ≠ 0) :
    z*f*(dry/dry)+z*(1-f)*(wet/wet) = z := by
  rw [div_self hd, div_self hw]
  ring

/-- Directional positivity of a damped normal matrix. -/
theorem damping_positive {ι : Type} (s : Finset ι) (w projected : ι → ℝ)
    (hw : ∀ i ∈ s, 0 ≤ w i) (d normSq : ℝ) (hd : 0 < d) (hn : 0 < normSq) :
    0 < (∑ i in s, w i * projected i ^ 2) + d*normSq :=
  add_pos_of_nonneg_of_pos (Finset.sum_nonneg fun i hi =>
    mul_nonneg (hw i hi) (sq_nonneg _)) (mul_pos hd hn)

/-- Scalar direct measurement with independent errors. The optimal gain
    gives the simplified covariance and minimises the posterior variance. -/
theorem kalman_scalar (p r k : ℝ) (hp : 0 ≤ p) (hr : 0 < r) :
    (1-p/(p+r))*p ≤ (1-k)^2*p+k^2*r := by
  have hs : 0 < p+r := by positivity
  have eq : ((1-k)^2*p+k^2*r) - (1-p/(p+r))*p = ((p+r)*k-p)^2/(p+r) := by
    field_simp [ne_of_gt hs]
    ring
  exact sub_nonneg.mp (eq.symm ▸ div_nonneg (sq_nonneg _) hs.le :
    0 ≤ ((1-k)^2*p+k^2*r) - (1-p/(p+r))*p)

theorem tdoa_common (a b c d satelliteA satelliteB rover base : ℝ) :
    ((a+rover+satelliteA)-(b+base+satelliteA)) -
    ((c+rover+satelliteB)-(d+base+satelliteB)) = (a-b)-(c-d) := by ring

/-- Normalised complex cross-correlation has squared magnitude at most 1
    when both energies are positive. The cross-multiplied bound also allows
    zero signal energy. R + iI is sum(conj(template) * signal). -/
theorem correlation_bound {ι : Type} (s : Finset ι) (a b x y : ι → ℝ)
    (A R I : ℝ) (ha : 0 < A) (e : ∑ j in s, (a j^2 + b j^2) = A)
    (re : ∑ j in s, (a j*x j + b j*y j) = R)
    (im : ∑ j in s, (a j*y j - b j*x j) = I) :
    R^2+I^2 ≤ A*(∑ j in s, (x j^2+y j^2)) := by
  have bound : 0 ≤ A^2*(∑ j in s, (x j^2+y j^2)) +
      (R^2+I^2)*(∑ j in s, (a j^2+b j^2)) -
      2*A*R*(∑ j in s, (a j*x j+b j*y j)) -
      2*A*I*(∑ j in s, (a j*y j-b j*x j)) := by
    simp only [Finset.mul_sum, ← Finset.sum_add_distrib, ← Finset.sum_sub_distrib]
    apply Finset.sum_nonneg
    intro j _
    have h := add_nonneg (sq_nonneg (A*x j - R*a j + I*b j))
      (sq_nonneg (A*y j - R*b j - I*a j))
    linarith
  rw [e,re,im] at bound
  apply (mul_le_mul_left ha).mp
  linarith

/-- Unnormalised radix-two FFT butterfly energy identity, including twiddle. -/
theorem butterfly_energy (x y a b s c : ℝ) (unit : s^2+c^2=1) :
    (x+(a*c+b*s))^2+(y+(b*c-a*s))^2+(x-(a*c+b*s))^2+(y-(b*c-a*s))^2 =
      2*(x^2+y^2+a^2+b^2) := by linarith [rotation_norm a b s c unit]

/-- A dominated path reaching the same trellis state cannot overtake
    the survivor after a common suffix. -/
theorem viterbi_survivor (weak strong suffix : ℝ) (h : weak ≤ strong) :
    weak + suffix ≤ strong + suffix := add_le_add_right h _

/-- Normalised min-sum exclusion of the unique smallest magnitude. -/
theorem minsum_exclusion (m next a b c d e : ℝ)
    (h : next = min a (min b (min c (min d e)))) (hm : m < next) :
    min m (min a (min b (min c (min d e)))) = m ∧
    next ≤ a ∧ next ≤ b ∧ next ≤ c ∧ next ≤ d ∧ next ≤ e := by
  rw [← h, min_eq_left hm.le]
  have hn := h.le
  simp only [le_min_iff] at hn
  exact ⟨rfl, hn⟩

/-- Two linearised observations of the same radial error and clock (metres).
    This uses distinct projections and a single common clock. Independent beam
    offsets would introduce additional unknowns. -/
theorem radial_clock_separation (a b r clock y z : ℝ)
    (geometry : a ≠ b) (h1 : y = a*r-clock) (h2 : z = b*r-clock) :
    (y-z)/(a-b) = r ∧ a*((y-z)/(a-b))-y = clock := by
  have hr : (y-z)/(a-b) = r := by
    apply (div_eq_iff (sub_ne_zero.mpr geometry)).2
    rw [h1,h2]
    ring
  exact ⟨hr, by rw [hr,h1]; ring⟩

/-- Differential noise is amplified by the reciprocal projection gap. -/
theorem radial_noise (a b r clock e f : ℝ) (geometry : a ≠ b) :
    ((a*r-clock+e)-(b*r-clock+f))/(a-b)-r = (e-f)/(a-b) := by
  field_simp [sub_ne_zero.mpr geometry]
  ring

/-- Any pair of beam offsets can absorb the same radial perturbation
    when they are estimated without a physical tie. -/
theorem free_beam_gauge (a b r u v shift : ℝ) :
    a*(r+shift)-(u+a*shift) = a*r-u ∧
    b*(r+shift)-(v+b*shift) = b*r-v := by constructor <;> ring

/-- Residual r is float minus rounded cycles. Every nonzero integer change
    pays at least the nearest adjacent cost, including the half-cycle tie. -/
theorem phase_cycle_gap (r : ℝ) (m : ℤ) (hm : m ≠ 0) (hr : |r| ≤ 1/2) :
    1 - 2*|r| ≤ ((m : ℝ)-r)^2 - r^2 := by
  have h : (1 : ℝ) ≤ |(m : ℝ)| := by exact_mod_cast Int.one_le_abs hm
  have h1 : 0 ≤ |(m : ℝ)|-1 := by linarith
  have h2 : 0 ≤ |(m : ℝ)|+1-2*|r| := by linarith
  have h3 := le_abs_self ((m : ℝ)*r)
  rw [abs_mul] at h3
  nlinarith [mul_nonneg h1 h2, sq_abs (m : ℝ)]

/-- The signed one-cycle change toward the float estimate attains the gap. -/
theorem phase_adjacent_gap (r : ℝ) :
    ((if 0 ≤ r then (1 : ℝ) else -1)-r)^2 - r^2 = 1-2*|r| := by
  by_cases h : 0 ≤ r
  · rw [if_pos h, abs_of_nonneg h]
    ring
  · rw [if_neg h, abs_of_neg (lt_of_not_ge h)]
    ring

/-- For diagonal inverse variances the smallest component gap is a lower
    bound for every distinct integer vector, even a multi-channel change. -/
theorem phase_vector_bound {ι : Type} (s : Finset ι) (w r : ι → ℝ) (m : ι → ℤ)
    (hw : ∀ i ∈ s, 0 < w i) (hr : ∀ i ∈ s, |r i| ≤ 1/2)
    (j : ι) (hj : j ∈ s)
    (hmin : ∀ i ∈ s, w j * (1-2*|r j|) ≤ w i * (1-2*|r i|))
    (changed : ∃ i ∈ s, m i ≠ 0) :
    w j * (1-2*|r j|) ≤ (∑ i in s, w i * ((m i : ℝ)-r i)^2) -
      ∑ i in s, w i * r i^2 := by
  rw [← Finset.sum_sub_distrib]
  obtain ⟨k,hk,hne⟩ := changed
  have bound (i : ι) (hi : i ∈ s) (hn : m i ≠ 0) :
      w j * (1-2*|r j|) ≤ w i * ((m i : ℝ)-r i)^2 - w i * r i^2 := by
    rw [← mul_sub]
    exact (hmin i hi).trans (mul_le_mul_of_nonneg_left
      (phase_cycle_gap (r i) (m i) hn (hr i hi)) (hw i hi).le)
  apply (bound k hk hne).trans
  apply Finset.single_le_sum _ hk
  intro i hi
  by_cases hn : m i = 0
  · simp [hn, neg_sq]
  · apply le_trans _ (bound i hi hn)
    exact mul_nonneg (hw j hj).le (by linarith [hr j hj])

/-- A one-channel runner-up realizes the preceding lower bound at j. -/
theorem phase_vector_witness {ι : Type} [DecidableEq ι] (s : Finset ι)
    (w r : ι → ℝ) (j : ι) (hj : j ∈ s) :
    (∑ i in s, w i * ((if i = j then (if 0 ≤ r j then (1 : ℝ) else -1) else 0)-r i)^2) -
      (∑ i in s, w i * r i^2) = w j * (1-2*|r j|) := by
  rw [← Finset.sum_sub_distrib, Finset.sum_eq_single_of_mem j hj]
  · rw [if_pos rfl, ← mul_sub, phase_adjacent_gap]
  · intro i _ h
    simp [h, neg_sq]

/-- A threshold strictly greater than one rejects a positive-score tie. -/
theorem phase_tie_rejected (best threshold w r : ℝ) (hb : 0 < best)
    (ht : 1 < threshold) (half : |r| = 1/2) :
    (best+w*(1-2*|r|))/best < threshold := by
  apply (div_lt_iff hb).2
  rw [half]
  nlinarith

/-- A separate bounded reference can certify an integer label only under
    the hypothesis that it really bounds the unknown true label. -/
theorem phase_anchor_unique (candidate truth : ℤ) (center bound : ℝ)
    (small : bound < 1/2) (hc : |(candidate : ℝ)-center| ≤ bound)
    (ht : |(truth : ℝ)-center| ≤ bound) : candidate = truth := by
  by_contra h
  have hgap : (1 : ℝ) ≤ |((candidate-truth : ℤ) : ℝ)| := by
    exact_mod_cast Int.one_le_abs (sub_ne_zero.mpr h)
  rw [Int.cast_sub] at hgap
  have close : |(candidate : ℝ)-(truth : ℝ)| < 1 := by
    rw [abs_lt]
    constructor <;> linarith [(abs_le.mp hc).1, (abs_le.mp hc).2, (abs_le.mp ht).1, (abs_le.mp ht).2]
  exact (not_le.mpr close) hgap

/-- A joint integer shift of a candidate and float estimate cannot change
    a weighted residual. A high ratio alone does not recover the origin. -/
theorem phase_shift_score (n k : ℤ) (x w : ℝ) :
    w * (↑(n+k) - (x + k))^2 = w * ((n : ℝ)-x)^2 := by
  rw [Int.cast_add]
  ring

/-- For equal-energy zero-cross-term errors, differencing gives twice
    the energy, matching a single stream scaled by the square root of two.
    This moment identity is not an independence test on a recording. -/
theorem phase_difference_energy {ι : Type} (s : Finset ι) (x y : ι → ℝ) (scale : ℝ)
    (same : ∑ i in s, y i^2 = ∑ i in s, x i^2)
    (cross : ∑ i in s, x i*y i = 0) (hs : scale^2 = 2) :
    (∑ i in s, (x i-y i)^2) = 2*(∑ i in s, x i^2) ∧
    (∑ i in s, (scale*x i)^2) = 2*(∑ i in s, x i^2) := by
  constructor
  · have split : (∑ i in s, (x i-y i)^2) =
        (∑ i in s, x i^2) + (∑ i in s, y i^2) - 2*(∑ i in s, x i*y i) := by
      rw [Finset.mul_sum, ← Finset.sum_add_distrib, ← Finset.sum_sub_distrib]
      apply Finset.sum_congr rfl
      intro i _
      ring
    rw [split, same, cross]
    ring
  · rw [Finset.mul_sum]
    apply Finset.sum_congr rfl
    intro i _
    rw [mul_pow, hs]

/-- The reference nuisance offset minimizes the weighted sum of squares.
    The reference observation itself has residual zero and weight q. -/
theorem reference_profile {ι : Type} (s : Finset ι) (w d : ι → ℝ) (q t u : ℝ)
    (normal : ∑ i in s, w i * (d i-t) = q*t) :
    q*u^2 + (∑ i in s, w i*(d i-u)^2) =
    q*t^2 + (∑ i in s, w i*(d i-t)^2) + (q+∑ i in s, w i)*(u-t)^2 := by
  have expand : (∑ i in s, w i*(d i-u)^2) =
      (∑ i in s, w i*(d i-t)^2) + (∑ i in s, w i)*(u-t)^2 -
      (∑ i in s, w i*(d i-t))*(2*(u-t)) := by
    rw [Finset.sum_mul, Finset.sum_mul, ← Finset.sum_add_distrib, ← Finset.sum_sub_distrib]
    apply Finset.sum_congr rfl
    intro i _
    ring
  rw [expand, normal]
  ring

/-- Re-referencing every link and the common offset preserves the full
    lifted objective. The reference row remains in the sum. -/
theorem reference_datum {ι : Type} (s : Finset ι) (w d : ι → ℝ) (a b t : ℝ) :
    (∑ i in s, w i*((d i-a)-(t-a))^2) =
    (∑ i in s, w i*((d i-b)-(t-b))^2) := by
  apply Finset.sum_congr rfl
  intro i _
  ring

/-- At a fixed offset in the sweep, the two breakpoints of each
    centered residual give a nearest integer (both choices fit at ties). -/
theorem reference_breakpoints (r t : ℝ) (hr : |r| ≤ 1/2) (ht : |t| ≤ 1) :
    |r-t-(if t < r-1/2 then (1 : ℝ) else if t < r+1/2 then 0 else -1)| ≤ 1/2 := by
  obtain ⟨a,b⟩ := abs_le.mp hr
  obtain ⟨c,d⟩ := abs_le.mp ht
  split_ifs <;> rw [abs_le] <;> constructor <;> linarith

/-- Outside the sweep, two distinct whole-cycle shifts strictly improve
    the reference penalty while every target residual stays unchanged. -/
theorem reference_window (q t : ℝ) (hq : 0 < q) (ht : 1 < |t|) :
    ∃ a b : ℤ, a ≠ 0 ∧ b ≠ 0 ∧ a ≠ b ∧
      q*(t-a)^2 < q*t^2 ∧ q*(t-b)^2 < q*t^2 ∧
      ∀ x : ℝ, (x-a)-(t-a) = x-t ∧ (x-b)-(t-b) = x-t := by
  rcases lt_abs.mp ht with hp | hn
  · refine ⟨1,2,by decide,by decide,by decide,?_,?_,?_⟩
    · apply mul_lt_mul_of_pos_left _ hq
      norm_num
      nlinarith
    · apply mul_lt_mul_of_pos_left _ hq
      norm_num
      nlinarith
    · intro x
      constructor <;> ring
  · refine ⟨-1,-2,by decide,by decide,by decide,?_,?_,?_⟩
    · apply mul_lt_mul_of_pos_left _ hq
      norm_num
      nlinarith
    · apply mul_lt_mul_of_pos_left _ hq
      norm_num
      nlinarith
    · intro x
      constructor <;> ring

/-- Two latches shifted together satisfy the same pair difference, but
    an independent commanded zero detects every nonzero initial shift. -/
theorem origin_paired_reset (preset shift : ℤ) :
    (preset+shift)-shift = preset ∧
    ((preset+shift = preset ∧ 0+shift = 0) ↔ shift = 0) := by
  simp

/-- Given a valid independent prediction bound, an additional nonzero
    whole cycle cannot pass the cumulative comparison to the first latch. -/
theorem origin_bridge (err bound : ℝ) (shift : ℤ) (hs : shift ≠ 0)
    (he : |err| ≤ bound) (hb : bound < 1/2) : bound < |err + shift| := by
  have h : (1 : ℝ) ≤ |(shift : ℝ)| := by exact_mod_cast Int.one_le_abs hs
  have triangle := abs_sub (err+(shift : ℝ)) err
  rw [add_sub_cancel_left] at triangle
  linarith

/-- For one beam, center the radial projections a and observed residuals y.
    Only within-beam variation survives elimination of that beam's clock. -/
theorem beam_clock_profile {ι : Type} (s : Finset ι) (w a y : ι → ℝ)
    (A Y r c : ℝ) (ha : ∑ i in s, w i*(a i-A) = 0)
    (hy : ∑ i in s, w i*(y i-Y) = 0) :
    (∑ i in s, w i*(a i*r-c-y i)^2) =
    (∑ i in s, w i*((a i-A)*r-(y i-Y))^2) + (∑ i in s, w i)*(A*r-Y-c)^2 := by
  have expand : (∑ i in s, w i*(a i*r-c-y i)^2) =
      (∑ i in s, w i*((a i-A)*r-(y i-Y))^2) + (∑ i in s, w i)*(A*r-Y-c)^2 +
      ((∑ i in s, w i*(a i-A))*r - (∑ i in s, w i*(y i-Y)))*(2*(A*r-Y-c)) := by
    rw [Finset.sum_mul, Finset.sum_mul, ← Finset.sum_sub_distrib, Finset.sum_mul,
        ← Finset.sum_add_distrib, ← Finset.sum_add_distrib]
    apply Finset.sum_congr rfl
    intro i _
    ring
  rw [expand,ha,hy]
  ring

/-- The profiled normal equation includes an optional independent radius
    with weight p. Positive total information makes the minimizer unique. -/
theorem radial_profile_minimum {ι : Type} (s : Finset ι) (w a y : ι → ℝ)
    (p z r u : ℝ) (normal : (p + ∑ i in s, w i*(a i)^2)*r =
      p*z + ∑ i in s, w i*a i*y i)
    (info : 0 < p + ∑ i in s, w i*(a i)^2) (other : u ≠ r) :
    p*(r-z)^2 + (∑ i in s, w i*(a i*r-y i)^2) <
    p*(u-z)^2 + (∑ i in s, w i*(a i*u-y i)^2) := by
  have expand (v : ℝ) : (∑ i in s, w i*(a i*v-y i)^2) =
      (∑ i in s, w i*(a i)^2)*v^2 - (∑ i in s, w i*a i*y i)*(2*v) +
      (∑ i in s, w i*(y i)^2) := by
    rw [Finset.sum_mul, Finset.sum_mul, ← Finset.sum_sub_distrib, ← Finset.sum_add_distrib]
    apply Finset.sum_congr rfl
    intro i _
    ring
  rw [expand, expand]
  have gap := mul_pos info (sq_pos_of_ne_zero (u-r) (sub_ne_zero.mpr other))
  linarith [congrArg (fun x : ℝ => x*(2*(u-r))) normal]

/-- Radial variance V and per-beam precision W. The recovered clock
    variance and radial-clock covariance retain a positive determinant. -/
theorem beam_covariance (V W A : ℝ) (hv : 0 < V) (hw : 0 < W) :
    V*(1/W+A^2*V)-(A*V)^2 = V/W ∧ 0 < V/W := by
  constructor
  · ring
  · exact div_pos hv hw

/-- Disjoint 240 MHz intervals even before the 1.2 MHz bin grid is applied.
    A centre belongs to the half-open slot, not to the guard band. -/
theorem downlink_guard (i j f : ℝ) (order : i + 1 ≤ j)
    (left : f < 353.8 + 250*i + 120) :
    f + 10 < 353.8 + 250*j - 120 := by
  linarith

/-- Bin centres on a 1.2 MHz grid fill exactly 200 slots in [a,a+240).
    The starting index is the ceiling of a / 1.2. -/
theorem downlink_bins (a : ℝ) (k n : ℤ)
    (prev : 6 * ((k:ℝ)-1) < 5*a) (first : 5*a ≤ 6 * (k:ℝ)) :
    (5*a ≤ 6 * (n:ℝ) ∧ 6 * (n:ℝ) < 5*(a + 240)) ↔ k ≤ n ∧ n < k+200 := by
  constructor
  · rintro ⟨lo,hi⟩
    constructor
    · by_contra bad
      have h : n+1 ≤ k := Int.add_one_le_of_lt (lt_of_not_ge bad)
      have t : (n:ℝ)+1 ≤ (k:ℝ) := by exact_mod_cast h
      linarith
    · by_contra bad
      have t : (k:ℝ)+200 ≤ (n:ℝ) := by exact_mod_cast le_of_not_gt bad
      linarith
  · rintro ⟨lo,hi⟩
    have l : (k:ℝ) ≤ (n:ℝ) := by exact_mod_cast lo
    have t : n+1 ≤ k+200 := Int.add_one_le_of_lt hi
    have u : (n:ℝ)+1 ≤ (k:ℝ)+200 := by exact_mod_cast t
    constructor <;> linarith

/-- Integrating normalized complex bins in linear power before converting to dB. -/
theorem downlink_power {ι : Type} (s : Finset ι) (x y : ι → ℝ) (n : ℝ) :
    (∑ i in s, ((x i/n)^2 + (y i/n)^2)) =
    (∑ i in s, ((x i)^2+(y i)^2)) / n^2 := by
  rw [Finset.sum_div]
  apply Finset.sum_congr rfl
  intro i _
  rw [div_pow, div_pow, add_div]

/-- Metre error from a B-minus-A clock bias (seconds) and a local cycle
    offset. The ideal differential propagation time is d / c. -/
theorem downlink_pair (d c dt lam k : ℝ) (hc : c ≠ 0) (hl : lam ≠ 0) :
    ((d/c+dt)*c/lam+k)*lam-d = c*dt+k*lam := by
  field_simp
  ring

end LeoSOP
