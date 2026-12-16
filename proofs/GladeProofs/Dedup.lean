/-!
# (b) dedup: a packet id reaches the UI at most once, also across a restart

Mirrors `Forager.receive` (glade/forest/forager.py:175-193) and `Store.add_incoming`
(glade/store/store.py:78-86). The database is the only state: `seen` (table `seen`) and
`shown` (the RECEIVED rows of `baskets`, each one announced to the UI once). Nothing about
dedup lives in memory, so a restart changes nothing.

Not modelled: threads. `add_incoming` is one SQLite transaction under one lock, so the
model treats it as atomic; `test_properties.py` hammers it from many threads.
-/
namespace Glade

structure Db where
  seen : List Nat      -- store.py:32-35 table `seen`
  shown : List Nat     -- ids for which add_incoming returned True (the UI was told)

def Db.empty : Db := { seen := [], shown := [] }

/-- One packet arrives. `ok` stands for everything `receive` checks before it writes:
parse, signature, "not our own packet", and that it opens with our key
(forager.py:177-190). Returns the new database and whether the UI is told. -/
def arrive (db : Db) (id : Nat) (ok : Bool) : Db × Bool :=
  if ok = false then (db, false)                        -- dropped silently, nothing written
  else if id ∈ db.seen then (db, false)                 -- store.py:81-83: INSERT OR IGNORE, rowcount 0
  else ({ seen := id :: db.seen, shown := id :: db.shown }, true)   -- store.py:84-86

inductive DedupEv
  | arrive (id : Nat) (ok : Bool)
  | restart      -- close and reopen the SQLite file: durable, so nothing changes

def dedupStep (db : Db) : DedupEv → Db
  | .arrive id ok => (arrive db id ok).1
  | .restart => db

def dedupRun (db : Db) (evs : List DedupEv) : Db := evs.foldl dedupStep db

/-- Every id the UI was told about: nothing twice. -/
def DedupInv (db : Db) : Prop := db.shown.Nodup ∧ ∀ x ∈ db.shown, x ∈ db.seen

theorem dedup_inv_empty : DedupInv Db.empty := by simp [DedupInv, Db.empty]

theorem dedup_inv_step (db : Db) (e : DedupEv) (h : DedupInv db) : DedupInv (dedupStep db e) := by
  cases e with
  | restart => exact h
  | arrive id ok =>
    obtain ⟨hn, hs⟩ := h
    simp only [dedupStep, arrive]
    split
    · exact ⟨hn, hs⟩
    · split
      · exact ⟨hn, hs⟩
      · rename_i _ hnot
        refine ⟨?_, ?_⟩
        · exact List.nodup_cons.mpr ⟨fun hm => hnot (hs _ hm), hn⟩
        · intro x hx
          rcases List.mem_cons.mp hx with rfl | hx
          · simp
          · exact List.mem_cons_of_mem _ (hs x hx)

/-- Any sequence of arrivals (duplicates, junk, restarts in between): never shown twice. -/
theorem never_shown_twice (evs : List DedupEv) : (dedupRun Db.empty evs).shown.Nodup := by
  have : ∀ (l : List DedupEv) (db : Db), DedupInv db → DedupInv (dedupRun db l) := by
    intro l; induction l with
    | nil => intro db h; exact h
    | cons e es ih => intro db h; exact ih _ (dedup_inv_step db e h)
  exact (this evs Db.empty dedup_inv_empty).1

/-- A packet that fails a check changes nothing: junk cannot fill the seen table. -/
theorem invalid_changes_nothing (db : Db) (id : Nat) : arrive db id false = (db, false) := by
  simp [arrive]

/-- A copy of something already accepted: dropped, nothing changes. -/
theorem duplicate_changes_nothing (db : Db) (id : Nat) (h : id ∈ db.seen) :
    arrive db id true = (db, false) := by
  simp [arrive, h]

/-- A restart in the middle changes nothing (this is the modelling assumption the Python
test `test_seen_ids_survive_a_restart` checks against the real SQLite file). -/
theorem restart_changes_nothing (db : Db) : dedupStep db .restart = db := rfl

/-- The first valid copy is shown. -/
theorem first_copy_is_shown (db : Db) (id : Nat) (h : id ∉ db.seen) :
    (arrive db id true).2 = true := by
  simp [arrive, h]

end Glade
