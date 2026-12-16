/-!
# (c) the retry / state machine of one basket

Mirrors `Store.start_attempt`, `mark_sent`, `mark_failed`, `reset_attempts`
(glade/store/store.py:94-120) and, in glade/forest/forager.py, `backoff` (37-39),
`gave_up` (42-43), `_attempt` (142-147), `tick` (155-163), `_peer_back` (165-172) and the
reset in `start` (66-84).

One basket at a time: the Forager treats baskets independently, and the SQL statements
filter on `id` (and on `to_addr` for the announce reset). Not modelled: threads and clocks
(the "is it due?" test of `tick` becomes a free yes/no choice, which makes every theorem
hold for all clocks), what a transport really does with a packet, the stored times.
-/
namespace Glade

/-- core/basket.py `BasketState`. -/
inductive St | sent | pending | toRetry | received
  deriving DecidableEq

/-- One row of `baskets` (state, attempt, to_addr) plus whether it has a row in `outbox`. -/
structure B where
  st : St
  attempt : Nat
  inOutbox : Bool
  peer : Nat

/-- forager.py:21 -/
def MAX_ATTEMPTS : Nat := 8

/-- store.py `start_attempt`:
`UPDATE ... SET attempt = attempt + 1, state = PENDING WHERE id = ? AND state IN (PENDING, TO_RETRY)`. -/
def startAttempt (b : B) : B :=
  match b.st with
  | .pending | .toRetry => { b with attempt := b.attempt + 1, st := .pending }
  | .sent | .received => b

/-- store.py `mark_sent`: `UPDATE ... SET state = SENT WHERE id = ? AND state IN (PENDING, TO_RETRY)`,
then `DELETE FROM outbox` (always runs). -/
def markSent (b : B) : B :=
  match b.st with
  | .pending | .toRetry => { b with st := .sent, inOutbox := false }
  | .sent | .received => { b with inOutbox := false }

/-- The versions before the fix of bug 2 (`WHERE ... state != SENT`), kept to document it. -/
def startAttemptOld (b : B) : B :=
  if b.st = .sent then b else { b with attempt := b.attempt + 1, st := .pending }
def markSentOld (b : B) : B :=
  if b.st = .sent then { b with inOutbox := false } else { b with st := .sent, inOutbox := false }

/-- store.py:109-114 `mark_failed`: `... SET state = TO_RETRY WHERE id = ? AND state = PENDING`. -/
def markFailed (b : B) : B :=
  if b.st = .pending then { b with st := .toRetry } else b

/-- store.py:116-120 `reset_attempts(to_addr)`: `SET attempt = 0 WHERE id IN (SELECT id FROM
outbox) AND (to_addr matches)`. `who = none` is "every contact". -/
def resetAttempts (who : Option Nat) (b : B) : B :=
  if b.inOutbox ∧ (who = none ∨ who = some b.peer) then { b with attempt := 0 } else b

/-- forager.py:142-147 `_attempt`: with no transport nothing is tried (line 143-144). -/
def attemptOp (hasT : Bool) (b : B) : B := if hasT then startAttempt b else b

/-- forager.py:42-43 `gave_up`. -/
def gaveUp (b : B) : Bool := decide (b.st = .toRetry ∧ b.attempt ≥ MAX_ATTEMPTS)

/-- forager.py:37-39 `backoff`, in whole seconds (the real one is a float). -/
def backoff (attempt : Nat) : Nat := min (15 * 2 ^ (attempt - 1)) 300

/-- What can happen to a basket we sent. -/
inductive Ev
  /-- forager.py `tick`. `due` is "attempt == 0 or now >= last + backoff" (any value). -/
  | tick (due : Bool) (hasT : Bool)
  /-- forager.py:165-172 `_peer_back`: an announce, from this basket's contact or another. -/
  | peerBack (fromPeer : Bool) (hasT : Bool)
  /-- forager.py:149-153 `_result(ok = True)`: the ack (also a second or late one). -/
  | ack
  /-- `_result(ok = False)`: a failure or a timeout (also a late one). -/
  | nack
  /-- forager.py:71 `reset_attempts()` at `start()`, then `tick`. -/
  | restart (hasT : Bool)

def step (b : B) : Ev → B
  | .tick due hasT =>
      if b.inOutbox ∧ due = true then
        (if b.attempt < MAX_ATTEMPTS then attemptOp hasT b
         else markFailed b)    -- all attempts used, the last one never answered: failed (bug 3)
      else b
  | .peerBack fromPeer hasT =>
      if fromPeer then (let r := resetAttempts (some b.peer) b
                        if r.inOutbox then attemptOp hasT r else r)
      else b
  | .ack => markSent b
  | .nack => markFailed b
  | .restart hasT =>
      let r := resetAttempts none b
      if r.inOutbox ∧ r.attempt < MAX_ATTEMPTS then attemptOp hasT r else r

def run (b : B) (evs : List Ev) : B := evs.foldl step b

/-- forager.py:126-140 `send` then `_attempt`, with a transport: the new basket. -/
def fresh (peer : Nat) : B := { st := .pending, attempt := 0, inOutbox := true, peer := peer }

/-! ## SENT never goes back -/

theorem startAttempt_sent (b : B) (h : b.st = .sent) : startAttempt b = b := by
  simp [startAttempt, h]
theorem markFailed_sent (b : B) (h : b.st = .sent) : markFailed b = b := by simp [markFailed, h]
theorem resetAttempts_keeps_state (w : Option Nat) (b : B) : (resetAttempts w b).st = b.st := by
  unfold resetAttempts; split <;> rfl

/-- One event never takes a SENT basket out of SENT. -/
theorem sent_stays_sent (b : B) (e : Ev) (h : b.st = .sent) : (step b e).st = .sent := by
  cases e <;>
    simp only [step, attemptOp, startAttempt, resetAttempts, markSent, markFailed] <;>
    (repeat' split) <;> simp_all

/-- Any sequence of events: SENT stays SENT, so it never becomes PENDING or TO_RETRY again. -/
theorem sent_absorbing (b : B) (evs : List Ev) (h : b.st = .sent) : (run b evs).st = .sent := by
  induction evs generalizing b with
  | nil => exact h
  | cons e es ih => exact ih _ (sent_stays_sent b e h)

theorem sent_is_never_pending_or_to_retry (b : B) (evs : List Ev) (h : b.st = .sent) :
    (run b evs).st ≠ .pending ∧ (run b evs).st ≠ .toRetry := by
  rw [sent_absorbing b evs h]; simp

/-! ## RECEIVED is terminal (bug 2, docs/bugs-m1.md, fixed) -/

/-- One event never takes a RECEIVED basket out of RECEIVED. -/
theorem received_stays_received (b : B) (e : Ev) (h : b.st = .received) : (step b e).st = .received := by
  cases e <;>
    simp only [step, attemptOp, startAttempt, resetAttempts, markSent, markFailed] <;>
    (repeat' split) <;> simp_all

theorem received_terminal (b : B) (evs : List Ev) (h : b.st = .received) : (run b evs).st = .received := by
  induction evs generalizing b with
  | nil => exact h
  | cons e es ih => exact ih _ (received_stays_received b e h)

/-- Before the fix, `start_attempt` on a RECEIVED basket made it PENDING ... -/
theorem old_received_becomes_pending (b : B) (h : b.st = .received) :
    (startAttemptOld b).st = .pending := by simp [startAttemptOld, h]

/-- ... and `mark_sent` made it SENT. -/
theorem old_received_becomes_sent (b : B) (h : b.st = .received) : (markSentOld b).st = .sent := by
  simp [markSentOld, h]

/-! ## attempts are bounded between two resets -/

def Inv (b : B) : Prop := b.attempt ≤ MAX_ATTEMPTS

theorem inv_step (b : B) (e : Ev) (h : Inv b) : Inv (step b e) := by
  unfold Inv at *
  have hM : MAX_ATTEMPTS = 8 := rfl
  cases e <;>
    simp only [step, attemptOp, startAttempt, resetAttempts, markSent, markFailed] <;>
    (repeat' split) <;> (try simp_all) <;> omega

/-- A new basket starts within budget, and no sequence of ticks, announces, acks, failures
and restarts ever pushes `attempt` past `MAX_ATTEMPTS` (8). -/
theorem attempts_bounded (peer : Nat) (evs : List Ev) : (run (fresh peer) evs).attempt ≤ MAX_ATTEMPTS := by
  have : ∀ (l : List Ev) (b : B), Inv b → Inv (run b l) := by
    intro l; induction l with
    | nil => intro b h; exact h
    | cons e es ih => intro b h; exact ih _ (inv_step b e h)
  exact this evs _ (by simp [Inv, fresh])

/-! ## an announce gives a fresh budget -/

/-- After the contact announces, an unsent basket for that contact has used at most one
attempt (the immediate one) and is not "gave up", however many attempts it had used. -/
theorem announce_gives_fresh_budget (b : B) (hin : b.inOutbox = true) (hasT : Bool) :
    (step b (.peerBack true hasT)).attempt ≤ 1 ∧ gaveUp (step b (.peerBack true hasT)) = false := by
  have r : (resetAttempts (some b.peer) b).attempt = 0 ∧ (resetAttempts (some b.peer) b).inOutbox = true := by
    simp [resetAttempts, hin]
  obtain ⟨r0, r1⟩ := r
  have key : ∀ c : B, c.attempt = 0 → (attemptOp hasT c).attempt ≤ 1 := by
    intro c hc; unfold attemptOp; split
    · unfold startAttempt; split <;> simp [hc]
    · simp [hc]
  simp only [step, r1, ite_true]
  have k := key _ r0
  refine ⟨k, ?_⟩
  unfold gaveUp
  rw [decide_eq_false_iff_not]
  rintro ⟨_, h8⟩
  have : MAX_ATTEMPTS = 8 := rfl
  omega

/-- The same at `start()`: a new run starts with a fresh budget. -/
theorem restart_gives_fresh_budget (b : B) (hin : b.inOutbox = true) (hasT : Bool) :
    (step b (.restart hasT)).attempt ≤ 1 := by
  have r0 : (resetAttempts none b).attempt = 0 := by simp [resetAttempts, hin]
  have r1 : (resetAttempts none b).inOutbox = true := by simp [resetAttempts, hin]
  simp only [step, r0, r1]
  simp only [MAX_ATTEMPTS]
  simp
  unfold attemptOp; split
  · unfold startAttempt; split <;> simp [r0]
  · simp [r0]

/-! ## 8 attempts with no answer end as failed (bug 3, docs/bugs-m1.md, fixed) -/

/-- If the last attempt (the 8th) never got an ack or a failure, the basket is PENDING with 8
attempts. Before the fix `tick` left it alone for ever (and `gave_up` needs TO_RETRY, so the UI
never said "failed"). Now the next due `tick` turns it into TO_RETRY, and it counts as gave up. -/
theorem exhausted_without_answer_becomes_failed (b : B) (hst : b.st = .pending)
    (ha : b.attempt = MAX_ATTEMPTS) (hin : b.inOutbox = true) (hasT : Bool) :
    (step b (.tick true hasT)).st = .toRetry ∧ gaveUp (step b (.tick true hasT)) = true := by
  have hn : ¬ b.attempt < MAX_ATTEMPTS := by omega
  simp [step, hin, markFailed, hst, gaveUp, ha, MAX_ATTEMPTS]

/-- ... and it does not use a ninth attempt. -/
theorem exhausted_tick_never_sends (b : B) (ha : MAX_ATTEMPTS ≤ b.attempt) (due hasT : Bool) :
    (step b (.tick due hasT)).attempt = b.attempt := by
  have hn : ¬ b.attempt < MAX_ATTEMPTS := by omega
  unfold step
  repeat' split
  all_goals simp_all [markFailed]
  all_goals split <;> simp_all

/-! ## backoff -/

theorem backoff_values : (List.range 7).map (fun i => backoff (i + 1)) = [15, 30, 60, 120, 240, 300, 300] := by
  decide

theorem backoff_capped (n : Nat) : backoff n ≤ 300 := Nat.min_le_right _ _

theorem backoff_mono (n m : Nat) (h : n ≤ m) : backoff n ≤ backoff m := by
  unfold backoff
  have : 15 * 2 ^ (n - 1) ≤ 15 * 2 ^ (m - 1) :=
    Nat.mul_le_mul_left _ (Nat.pow_le_pow_right (by decide) (by omega))
  exact Nat.le_min.mpr ⟨Nat.le_trans (Nat.min_le_left _ _) this, Nat.min_le_right _ _⟩

/-- Waiting before the 8th (last) attempt, in seconds: the time from the first attempt until
the Forager gives up and waits for an announce, 17 minutes 45 seconds. -/
theorem time_to_give_up : ((List.range 7).map (fun i => backoff (i + 1))).sum = 1065 := by decide

end Glade
