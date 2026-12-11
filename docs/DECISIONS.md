# Decisions

The user's decisions on `eos-wrapped` that hold for good and cannot be seen in
the code, sorted by topic. No session dates: an entry says what holds and
why. When a decision changes, its entry is replaced; superseded entries are
deleted. Not read at session start - look things up with `grep` or by
section.

## Who is included

- One page per main; the values of all its characters (Alliance Auth
  `CharacterOwnership` / corptools `CharacterAudit`) are summed - a player
  wants to see their year, not one character's.
- Exactly one alliance is configured (admin). A main is included when at
  least one of its characters is in that alliance **now**
  (`EveCharacter.alliance_id`); then all its characters count, also those
  outside the alliance. Membership "at some point in the year" was rejected:
  `CorporationHistory` knows corporations only, not alliances.

## Visibility

- A page is visible to its owner only until the owner shares it; then to
  every logged-in Auth user. No public link.
- Others see the main's name and the sums, never the per-character
  breakdown - it would reveal alts.
- The ranking lists only players who have shared.

## Snapshot

- Results are stored as a snapshot per month (`year`, `month`), built by a
  nightly Celery task with GROUP BY in the database. Only the running and the
  previous month are recomputed (ESI delivers late); older months stay as
  they are, so corptools' purge of old journal entries cannot change a
  review, and 2027 can be compared with 2026.

## Categories

- ISK earned: positive amounts in the character journal per ref_type;
  `player_donation` and `corporation_account_withdrawal` are left out
  entirely (also from strangers) - simpler than detecting transfers between
  alts.
- Ratting: net payout to the character from the character journal
  (`bounty_prizes`, `ess_escrow_transfer`), plus the favourite NPC from
  `CharacterBountyStat`.
- Trade: character journal `market_transaction`, not market orders - orders
  have no fill date.
- Extra categories in version 1: daily goals, missions, Ansiblex jumps,
  favourite NPC.
- PvP from zKillboard in version 1, including favourite weapon and ship:
  every killmail is loaded from ESI for that.

## Later

- Logins and LP are current values only (`CharacterAudit.total_logins`,
  `LoyaltyPoint.amount`): record them monthly from now on and use the
  difference.
- Signature scans need a counter per character in eos_sig_checker, which
  deletes signatures after two days and keeps only `last_checked_by`.
