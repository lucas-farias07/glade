/-!
# Packet: layout, id, signature scope, parse (a): packet id, (d): parse's length checks

Mirrors `glade/_mycel/packet.py`. A byte string is a `List Nat` (each entry stands for one byte).
SHA-256 and Ed25519 are NOT modelled: `H` and `V` are opaque, so every theorem below holds
for any hash and any signature scheme. What the model leaves out is listed in docs/proofs.md.
-/
namespace Glade

abbrev Bytes := List Nat

/-- packet.py:23 `VERSION = 1` -/
def VERSION : Nat := 1
/-- packet.py:24 `_HEADER = struct.Struct(">BB32s24sQ")`: 1 + 1 + 32 + 24 + 8 -/
def headerSize : Nat := 66
/-- packet.py:25 `_SIG_LEN = 64` -/
def sigLen : Nat := 64
/-- packet.py:26 `_BOX_OVERHEAD = 16` -/
def boxOverhead : Nat := 16
/-- packet.py:27 `MIN_LEN = _HEADER.size + _BOX_OVERHEAD + _SIG_LEN` -/
def minLen : Nat := headerSize + boxOverhead + sigLen

/-- packet.py:30-38 `Packet`. `sentMs` is the 8 bytes of `struct.pack(">Q", sent_ms)`
(the number itself is not modelled, only its width). `hops` is a `Nat` on purpose: Python's
`hopped()` does not stop it at 255, and the theorem `hopped_overflow` below is about that. -/
structure Packet where
  version : Nat
  hops : Nat
  sender : Bytes
  nonce : Bytes
  sentMs : Bytes
  ciphertext : Bytes
  signature : Bytes

/-- packet.py:40-44 `Packet.signed`: ver + sender + nonce + sent_ms + ciphertext (no hops). -/
def Packet.signed (p : Packet) : Bytes :=
  [p.version] ++ p.sender ++ p.nonce ++ p.sentMs ++ p.ciphertext

/-- SHA-256, abstract (packet.py:48 `hashlib.sha256`). -/
opaque H : Bytes → Bytes

/-- Ed25519 verification, abstract: public key, message, signature (packet.py:68). -/
opaque V : Bytes → Bytes → Bytes → Bool

/-- packet.py:46-48 `Packet.id`: first 8 bytes of SHA-256 over `signed + signature`.
There is no received-time argument anywhere, so the id cannot depend on it. -/
def Packet.id (p : Packet) : Bytes := (H (p.signed ++ p.signature)).take 8

/-- packet.py:50-52 `Packet.to_bytes`: header, ciphertext, signature. -/
def Packet.toBytes (p : Packet) : Bytes :=
  [p.version, p.hops] ++ p.sender ++ p.nonce ++ p.sentMs ++ p.ciphertext ++ p.signature

/-- packet.py:55-62 `parse`. `raw[a:b]` is `(raw.drop a).take (b - a)`; `raw[:-64]` end is
`raw.length - 64`. -/
def parse (raw : Bytes) : Option Packet :=
  if raw.length < minLen then none                       -- packet.py:56-57
  else if raw.getD 0 0 ≠ VERSION then none               -- packet.py:59-60
  else some
    { version := raw.getD 0 0, hops := raw.getD 1 0
      sender := (raw.drop 2).take 32
      nonce := (raw.drop 34).take 24
      sentMs := (raw.drop 58).take 8
      ciphertext := (raw.drop headerSize).take (raw.length - headerSize - sigLen)
      signature := raw.drop (raw.length - sigLen) }       -- packet.py:61-62

/-- packet.py:65-71 `verify`. -/
def verify (p : Packet) : Bool := V p.sender p.signed p.signature

/-- packet.py:99-101 `hopped`: one more hop, everything else copied. -/
def hopped (p : Packet) : Packet := { p with hops := p.hops + 1 }

/-- What the Python fields must satisfy for `to_bytes` to be an honest encoding:
`struct` silently pads or cuts a `32s`/`24s` field of the wrong length, and raises
`struct.error` for a byte (`B`) over 255. A ciphertext is at least the 16 byte Box tag
(`MIN_LEN` accepts nothing shorter). -/
structure WellFormed (p : Packet) : Prop where
  version : p.version = VERSION
  hops : p.hops < 256
  sender : p.sender.length = 32
  nonce : p.nonce.length = 24
  sentMs : p.sentMs.length = 8
  ciphertext : boxOverhead ≤ p.ciphertext.length
  signature : p.signature.length = sigLen

/-! ## (d) length checks of `parse` -/

theorem minLen_is_146 : minLen = 146 := by decide

/-- No input shorter than `MIN_LEN` is accepted (packet.py:56). -/
theorem parse_short (raw : Bytes) (h : raw.length < minLen) : parse raw = none := by
  simp [parse, h]

/-- Anything `parse` accepts is at least `MIN_LEN` long, and has version 1. -/
theorem parse_accepts_only_long (raw : Bytes) (p : Packet) (h : parse raw = some p) :
    minLen ≤ raw.length ∧ p.version = VERSION := by
  unfold parse at h
  split at h
  · cases h
  · split at h
    · cases h
    · cases h
      refine ⟨by omega, ?_⟩
      simp_all

/-- `to_bytes` has exactly `66 + len(ciphertext) + 64` bytes. -/
theorem toBytes_length (p : Packet) (h : WellFormed p) :
    p.toBytes.length = headerSize + p.ciphertext.length + sigLen := by
  simp [Packet.toBytes, h.sender, h.nonce, h.sentMs, h.signature, headerSize]
  omega

/-- A well-formed packet is accepted by `parse` and comes back unchanged. -/
theorem parse_toBytes (p : Packet) (h : WellFormed p) : parse p.toBytes = some p := by
  have hl := toBytes_length p h
  have hc := h.ciphertext
  have hv := h.version
  have h1 : ¬ p.toBytes.length < minLen := by
    rw [hl]; simp only [minLen, headerSize, sigLen, boxOverhead] at *; omega
  have hv0 : p.toBytes.getD 0 0 = VERSION := by
    simp [Packet.toBytes, hv]
  have hn : p.toBytes.length - headerSize - sigLen = p.ciphertext.length := by
    rw [hl]; omega
  unfold parse
  simp only [h1, hv0, hn, ite_false, ne_eq, not_true_eq_false]
  cases p with
  | mk v hp s n m c g =>
    obtain ⟨hv, hh, hs, hn', hm, hc, hg⟩ := h
    simp only at *
    simp [Packet.toBytes, hs, hn', hm, hg, headerSize, sigLen, hv]
    have e1 : (s ++ (n ++ (m ++ (c ++ g)))) = (s ++ n ++ m) ++ (c ++ g) := by simp
    have l1 : (s ++ n ++ m).length = 64 := by simp [hs, hn', hm]
    refine ⟨?_, ?_, ?_⟩
    · rw [e1, List.drop_append_of_le_length (by omega)]
      simp [List.take_append, List.drop_append, hs, hn', hm]
    · rw [e1, List.drop_left' l1]
      simp
    · have : 32 + (24 + (8 + (c.length + 64))) - 62 = 66 + c.length := by omega
      have e2 : VERSION :: hp :: (s ++ (n ++ (m ++ (c ++ g)))) =
          ([VERSION, hp] ++ s ++ n ++ m ++ c) ++ g := by simp
      rw [this, e2]
      exact List.drop_left' (by simp [hs, hn', hm]; omega)


private theorem chunk (l : Bytes) (a n : Nat) : (l.drop a).take n ++ l.drop (a + n) = l.drop a := by
  rw [← List.drop_drop, List.take_append_drop]

/-- What `parse` accepts, `to_bytes` writes back byte for byte (no two different inputs give
the same packet, so the id of an accepted packet is the id of exactly these bytes). -/
theorem toBytes_parse (raw : Bytes) (p : Packet) (h : parse raw = some p) : p.toBytes = raw := by
  have hl : minLen ≤ raw.length := (parse_accepts_only_long raw p h).1
  unfold parse at h
  have h1 : ¬ raw.length < minLen := by omega
  simp only [h1, ite_false] at h
  split at h
  · cases h
  · cases h
    simp only [Packet.toBytes, minLen, headerSize, sigLen, boxOverhead] at *
    have e1 := chunk raw 66 (raw.length - 66 - 64)
    have e2 := chunk raw 58 8
    have e3 := chunk raw 34 24
    have e4 := chunk raw 2 32
    have k : 66 + (raw.length - 66 - 64) = raw.length - 64 := by omega
    rw [k] at e1
    simp only [List.append_assoc]
    rw [e1]
    simp only [Nat.reduceAdd] at e2 e3 e4
    rw [e2, e3, e4]
    have hne : raw ≠ [] := by intro e; simp [e] at hl
    obtain ⟨a, raw', rfl⟩ := List.exists_cons_of_ne_nil hne
    have hne' : raw' ≠ [] := by intro e; simp [e] at hl
    obtain ⟨b, rest, rfl⟩ := List.exists_cons_of_ne_nil hne'
    simp

/-! ## (a) the packet id -/

/-- The id ignores `hops` (any value). Relays can bump it without changing the id. -/
theorem id_ignores_hops (p : Packet) (h : Nat) : ({ p with hops := h } : Packet).id = p.id := rfl

/-- ... and so does the signature check: `hops` is outside the signature. -/
theorem verify_ignores_hops (p : Packet) (h : Nat) :
    verify ({ p with hops := h } : Packet) = verify p := rfl

theorem hopped_id (p : Packet) : (hopped p).id = p.id := rfl
theorem hopped_verify (p : Packet) : verify (hopped p) = verify p := rfl
theorem hopped_hops (p : Packet) : (hopped p).hops = p.hops + 1 := rfl

/-- The id is the first 8 bytes of SHA-256 over the wire bytes without byte 1 (the hops byte).
This is the sentence in packet.py's docstring, tied to `to_bytes`. -/
theorem id_is_hash_of_wire_without_hops (p : Packet) :
    p.id = (H (p.toBytes.eraseIdx 1)).take 8 := by
  simp [Packet.id, Packet.signed, Packet.toBytes]

/-- For every input `parse` accepts, the id is a function of the input bytes except byte 1:
two copies that differ only in the hops byte have the same id. -/
theorem same_id_if_only_hops_differ (a b : Bytes) (p q : Packet)
    (ha : parse a = some p) (hb : parse b = some q) (h : a.eraseIdx 1 = b.eraseIdx 1) :
    p.id = q.id := by
  rw [id_is_hash_of_wire_without_hops, id_is_hash_of_wire_without_hops,
      toBytes_parse a p ha, toBytes_parse b q hb, h]

/-- FINDING (see docs/bugs-m1.md, bug 1). `hopped` of a packet already at 255 hops is not
a packet any more: the hops byte would be 256, and Python's `to_bytes` raises `struct.error`.
The model reproduces this: the result is not `WellFormed`. A relay must check the hop limit
before calling `hopped` (M2), or `hopped` must refuse. -/
theorem hopped_overflow (p : Packet) (h : p.hops = 255) : ¬ WellFormed (hopped p) := by
  intro w
  have := w.hops
  simp [hopped, h] at this

/-- Up to 254 hops, `hopped` keeps a packet well-formed. -/
theorem hopped_wellformed (p : Packet) (w : WellFormed p) (h : p.hops < 255) :
    WellFormed (hopped p) :=
  { version := w.version, hops := by simp [hopped]; omega, sender := w.sender, nonce := w.nonce
    sentMs := w.sentMs, ciphertext := w.ciphertext, signature := w.signature }

end Glade
