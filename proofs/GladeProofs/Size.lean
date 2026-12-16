import GladeProofs.Packet
/-!
# (d) the message size limit

Mirrors `Forager.max_text_bytes` and the size check in `Forager.send`
(glade/forest/forager.py). The text is only a number of UTF-8 bytes here: the UTF-8
encoding itself (`text.encode()`) is Python's, and is checked by the conformance tests.
-/
namespace Glade

/-- forager.py:28 `DEFAULT_MAX_PACKET = 383` -/
def DEFAULT_MAX_PACKET : Nat := 383

/-- forager.py:102-105 `max_text_bytes`:
`max(0, min([383, *transports' max_packet]) - MIN_LEN)`.
Natural subtraction in Lean stops at 0, which is the `max(0, ...)`. -/
def maxTextBytes (transports : List Nat) : Nat :=
  (transports.foldl min DEFAULT_MAX_PACKET) - minLen

/-- forager.py:131-133: refused when `size > max_text_bytes`. (The empty check on line 129
is about whitespace and is not modelled: it only adds refusals.) -/
def accepted (transports : List Nat) (size : Nat) : Bool := size ≤ maxTextBytes transports

/-- A text of `n` bytes gives a ciphertext of `n + 16` (Box tag), so a packet of `n + 146`. -/
def packetLen (n : Nat) : Nat := headerSize + (n + boxOverhead) + sigLen

theorem packetLen_eq (n : Nat) : packetLen n = n + minLen := by
  simp [packetLen, minLen]; omega

/-- With the RNS transport alone (383) the limit is 237. -/
theorem limit_is_237 : maxTextBytes [383] = 237 := by decide
/-- With no transport at all the limit is the same: a message queued with the network off
still fits when it comes back. -/
theorem limit_without_network : maxTextBytes [] = 237 := by decide

theorem exactly_237_accepted : accepted [383] 237 = true := by decide
theorem exactly_238_refused : accepted [383] 238 = false := by decide

/-- The limit never goes above 237, whatever the transports say. -/
theorem limit_at_most_237 (ts : List Nat) : maxTextBytes ts ≤ 237 := by
  have : ∀ (l : List Nat) (a : Nat), a ≤ 383 → l.foldl min a ≤ 383 := by
    intro l; induction l with
    | nil => intro a h; simpa using h
    | cons x xs ih => intro a h; exact ih _ (by simp [Nat.min_def]; split <;> omega)
  have := this ts DEFAULT_MAX_PACKET (by decide)
  simp only [maxTextBytes, DEFAULT_MAX_PACKET, minLen, headerSize, sigLen, boxOverhead] at *
  omega

private theorem foldl_min_le (l : List Nat) (a : Nat) : l.foldl min a ≤ a := by
  induction l generalizing a with
  | nil => simp
  | cons x xs ih => exact Nat.le_trans (ih _) (by simp [Nat.min_def]; split <;> omega)

private theorem foldl_min_le_mem (l : List Nat) (a t : Nat) (h : t ∈ l) : l.foldl min a ≤ t := by
  induction l generalizing a with
  | nil => simp at h
  | cons x xs ih =>
    rcases List.mem_cons.mp h with rfl | h
    · exact Nat.le_trans (foldl_min_le xs _) (by simp [Nat.min_def]; split <;> omega)
    · exact ih _ h

theorem minLen_val : minLen = 146 := by decide

/-- An accepted text always makes a packet that fits every transport and the RNS limit. -/
theorem accepted_fits (ts : List Nat) (n : Nat) (h : accepted ts n = true) :
    packetLen n ≤ 383 ∧ ∀ t ∈ ts, minLen ≤ t → packetLen n ≤ t := by
  have hle : n ≤ ts.foldl min 383 - 146 := by
    simpa [accepted, maxTextBytes, DEFAULT_MAX_PACKET, minLen_val] using h
  have h0 := foldl_min_le ts 383
  refine ⟨?_, ?_⟩
  · rw [packetLen_eq, minLen_val]; omega
  · intro t ht hmin
    have := foldl_min_le_mem ts 383 t ht
    have hm := minLen_val
    rw [packetLen_eq]; omega

/-- ... and the limit is tight: one byte more and the packet is over the smallest network. -/
theorem refused_does_not_fit (ts : List Nat) (n : Nat) (h : accepted ts n = false)
    (hmin : minLen ≤ ts.foldl min DEFAULT_MAX_PACKET) :
    ts.foldl min DEFAULT_MAX_PACKET < packetLen n := by
  have hgt : ts.foldl min DEFAULT_MAX_PACKET - minLen < n := by
    exact Nat.lt_of_not_le (of_decide_eq_false h)
  rw [packetLen_eq]; omega

/-- The numbers in docs/03-messages.md: "é" is 2 bytes, an emoji 4. (Lean's String uses
UTF-8 like Python's `.encode()`.) -/
theorem utf8_widths : "a".utf8ByteSize = 1 ∧ "é".utf8ByteSize = 2 ∧ "🌲".utf8ByteSize = 4 := by
  decide

end Glade
