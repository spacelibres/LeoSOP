import Lake
open Lake DSL

package leosop

require mathlib from git
  "https://github.com/leanprover-community/mathlib4" @ "a45ae63747140c1b2cbad9d46f518015c047047a"

@[default_target]
lean_lib LeoSOP
