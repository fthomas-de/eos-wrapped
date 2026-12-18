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
- Exactly one alliance is configured (Settings page), for the reviews and the
  ranking alike. A main is included when at
  least one of its characters is in that alliance **now**
  (`EveCharacter.alliance_id`); then all its characters count, also those
  outside the alliance. Membership "at some point in the year" was rejected:
  `CorporationHistory` knows corporations only, not alliances.
- The ranking checks this on every view (2026-12-17), the reviews only when a
  month is built: who leaves is out of the ranking at once, but keeps their
  review until a rebuild.
- *Settings* holds what applies (alliance, years, public rankings), *Status*
  what runs (2026-12-17); both open with `view_status`.

## Visibility

- A page is visible to its owner only until the owner shares it; then to
  every logged-in Auth user. No public link.
- Only years activated on the Settings page can be opened (2026-12-16); any
  other is a 404, also by a changed URL. A new year starts inactive, chosen
  over opening the running year on its own. Whoever sees the Settings page
  switches the years and may open inactive ones, to check them first. The
  jobs do not look at it: a year closed now is complete when it opens.
- Others see the main's name and the sums, never the per-character
  breakdown - it would reveal alts.
- Every category of the ranking ranks everyone (records since 2026-12-15,
  year totals since 2026-12-16): who has not shared shows as "Anonymous",
  without portrait and link, but with value, ship and day.
- The ranking is one grid, sorted and coloured by theme, without headings
  (2026-12-16); chosen over headings per theme.
- Public categories (2026-12-16) are the exception to the rule above and to
  the zKillboard one below: ticked on the Settings page, they list everyone by
  name, shared or not, with the zKillboard link. Chosen: names over
  "Anonymous", one switch for all years over one per year. The review itself
  stays closed, so the name carries no link.
- The biggest kill stands once per killmail (2026-12-16), with "+N" and a
  tooltip for the other players on it: names of those who shared, the rest
  as a number of "Anonymous".
- The ship of the biggest kill and loss links to zKillboard (2026-12-16):
  in the ranking when at least one of our players on the kill has shared, on
  a loss when the victim has; on the review page always. zKillboard names
  everyone on the killmail, so the link can reveal an alt and players shown
  as "Anonymous" - the user knows and accepts this exception to the two
  rules above. The story mode has no links but one on its last slide, to
  the ranking (2026-12-17).
- The viewer's own rows are marked with "You" (2026-12-16), also a kill they
  were on under someone else's name. Not shared, their row still says
  "Anonymous"; showing them their own name there was offered and not chosen.
- A viewer outside the ten best of a card sees their own row below them, with
  its real place (2026-12-16). Without a value there is no row: showing "0" was
  offered and not chosen.

## Icons

- A symbol (Font Awesome) in every card title and the item's icon next to
  its row, on the review and the ranking page. The story stays without: it
  was offered and not chosen.

## Snapshot

- Results are stored as a snapshot per month (`year`, `month`), built by a
  nightly Celery task with GROUP BY in the database. Only the running and the
  previous month are recomputed (ESI delivers late); older months stay as
  they are, so corptools' purge of old journal entries cannot change a
  review, and 2027 can be compared with 2026.
- The exception is by hand: *Rebuild <year>* on the Status page rebuilds
  every month of the running year, closed ones too, like
  `eos_wrapped_backfill`. Chosen over rebuilding only the nightly two
  months or only missing ones; it asks first.
- Whoever sees the Status page (`view_status`) may start both jobs there; no
  permission of its own.
- The snapshot has no status line of its own (running, finished, aborted, as
  zKillboard has): the disabled button and the *Built* times are enough.

## Categories

- ISK earned: positive amounts in the character journal per ref_type;
  `player_donation` and `corporation_account_withdrawal` are left out
  entirely (also from strangers) - simpler than detecting transfers between
  alts. `gm_cash_transfer` is left out as well: ISK a GM hands out or takes
  back was not earned or spent in play.
- Ratting: net payout to the character from the character journal
  (`bounty_prizes`, `ess_escrow_transfer`), plus the favourite NPC from
  `CharacterBountyStat`.
- Trade: character journal, not market orders - orders have no fill date.
  Sales are `market_transaction` (positive only), purchases `market_escrow`
  (2026-12-17, production: 1.19 million `market_transaction` in 2026, none
  negative). Only purchases with the item in `reason` count: of 72.9 trillion
  ISK booked out, 47.1 have one; the rest averages 250 million an entry
  against 45 and may be held by open buy orders. Escrow coming back (3.0
  trillion, never with an item) is not ISK earned; ISK spent keeps all of it.
- Extra categories in version 1: daily goals, missions, Ansiblex jumps,
  favourite NPC.
- PvP from zKillboard in version 1, including favourite weapon and ship.
  Its list per character carries the whole killmail, so no ESI call per
  kill. Counted once per main via `killmail_id` and stored on the main, as
  contracts.
- Solo kills (2026-12-16): zKillboard's own mark, not a count of the
  attackers - so the number matches what players see there. Stored per
  killmail (`solo`); killmails fetched before it are fetched again once.
- Kills of blues do not count (2026-12-17), losses to them do. Blue is a
  standing above 0 in the alliance's own contact list (aa-contacts,
  `AllianceContact`), never one of a corporation's or a character's list, and
  the own alliance. Today's standings hold for the whole year, as there is no
  history. aa-contacts stays optional.
- Ranking by ISK spent on manufacturing and reactions (2026-12-16): the job
  fees of the character journal (`manufacturing`, `reaction`) only, without
  `industry_job_tax`. Research and copying likewise since 2026-12-17
  (`SCIENCE_REF_TYPES`). Insurance ranks the payouts, not the premiums.
- Activity: active days and hours, and the favourite time (weekday ×
  hour, EVE time), on the main; no heatmap. Without a login history,
  active means: journal spending except `transaction_tax` and
  `gm_cash_transfer`, plus
  `bounty_prizes`, mission rewards and `daily_goal_payouts`; killmails;
  industry job starts; mining days. Sales, incoming contracts and gifts
  arrive offline and do not count; `ess_escrow_transfer` neither, since it
  is not known whether it needs the pilot online. The numbers are a lower
  bound: flying or chatting leaves no trace.
- zKillboard is fetched nightly in a chain of small batches, never more
  than one worker at a time.
- Ratting, missions and daily goals get metrics of their own
  (`ratting_isk`, `mission_isk`, `daily_goal_isk`, net per character),
  although the same ISK is in ISK earned per ref_type: the page reads one
  metric instead of knowing which ref_types make up a category.
- Counts: missions (`agent_mission_reward`, one row per mission), daily
  goals and Ansiblex jumps (`structure_gate_jump`) as journal rows.
- Ansiblex routes (2026-12-16): jumps per pair of systems, both directions
  as one, from the gate's name in corptools' `EveLocation`. On production
  11 of 623 gates have one there, half of all jumps in 2026; the rest is
  shown as *Other Ansiblexes*. No ESI lookup for the unknown gates.
- ISK spent: negative amounts per ref_type, transfers left out as for ISK
  earned; trade shows sold (`isk_earned`, `market_transaction`) and bought
  (`market_bought`), Ansiblex its fees from `isk_spent`.
- Market taxes: amounts only, from `isk_spent` (`transaction_tax` = sales
  tax, `brokers_fee` = fee for placing and changing an order). No counts:
  a broker's fee is charged on every order change, so a count measures
  order fiddling, not trade.
- Mining: the snapshot stores the quantity per ore type, not ISK; the page
  values it at the current `OrePrice` and turns it into m³ with the
  type's volume - the review follows today's prices. corptools fetches no
  ore prices, and its `update_prices_for_types` fails in 3.5.0, so every
  build fetches those of the ores mined (Jita buy from Fuzzwork) into our
  own table. The ranking has a card for each, value and m³ (2026-12-17).
- Net worth (2026-12-17): the wallet, the escrow of buy orders, and at ESI's
  average price (`/markets/prices/`, the adjusted price where there is no
  average) assets, open sell orders, items of the character's own outstanding
  contracts and the implants of every clone. Left out: PLEX (user's choice),
  blueprint copies (no market price), corporation property. Items without a
  price count as 0 ISK (abyssal modules). corptools keeps what is owned now
  only, so only the running month stores it, and a closed month keeps the
  value of its last build; the review takes the latest month that has it, not
  the sum. A value per month, to show how it grew, starts with 2027 at the
  earliest. The ranking has a card like the other year totals: anonymous
  unless shared, the user accepted that a shared review shows the wealth.
  Stored per character and category, and per main its five most valuable
  items: one row per type and character would be about a million a month.
- Tables of other apps are never written to, in code or by hand; what is
  missing there gets a table of our own (user, 2026-12-17).
- Industry (month by `end_date`, cancelled and reverted jobs left out):
  jobs and runs in three groups (2026-12-17): manufacturing (activity 1),
  reactions (9, 11), and research and copying (the rest, invention included),
  each with its own card; runs per product for the first two, per blueprint
  worked on for the third. Each is ranked by the runs of the one item with the
  most (user, 2026-12-17: instead of all runs), the year and all characters
  added up, not the largest single job: runs, not units or value, the item
  named on anonymous rows too. All runs stand on the review only.
  Jobs, runs and products are only as complete as corptools' job list, and
  that misses most short jobs: corptools asks ESI without
  `include_completed`, so it sees a job only while it runs or waits to be
  delivered at one of its fetches. On production in 2026, 121,386 of the
  269,628 jobs whose fee is in the character journal (`context_id_type`
  `industry_job_id`) were stored (2026-12-18); a player who delivers
  boosters and reactions soon after they finish has none at all, while the
  fees on the same cards are complete. The user keeps it so and only
  documents it (2026-12-18). Turned down: counting the jobs from the
  journal's fees (no runs or products there), hiding the runs, and a fetch of
  our own with `include_completed` (ESI goes back 90 days only).
- Contracts (status finished, month by `date_completed`): count and ISK
  (`price + reward`) per contract type, stored on the main, not per
  character - a contract between alts is on both, and `contract_id` makes
  it one per main.
- Skills: the snapshot stores the last skill-point total of each month
  (`total_sp + unallocated_sp`, corptools' own `sp`: injected but not yet
  allocated points count);
  the page takes the gain of the year from it (December minus the last
  total before 2026, else "since <date>"). So the first run builds
  December 2025 as well. The value is that of the best character, not the
  sum of main and alts, on card, slide and ranking (user, 2026-12-17).
- Favourite NPC: kills per NPC type from `CharacterBountyStat`, month by
  the date of its journal entry.
- Highlights (2026-12-14), a card of their own and a slide after the
  intro. Records are the largest single value of the year, never a sum of
  months:
  - Longest streak: consecutive active days (the activity rules above,
    no login history exists), across months; the snapshot stores each
    active day (`active_day`, item_id = day of the month).
  - Most active month: the month with the most active hours; a tie goes
    to the earlier month.
  - Biggest kill and loss: the most valuable killmail per main, with the
    victim's ship (on a loss our own). The ship is stored per killmail
    (`victim_ship_type_id`); killmails fetched before it are fetched again
    once and filled in, none is deleted. The biggest kill counts ships
    only, no structures or deployables (2026-12-15), everywhere it shows;
    sums and the biggest loss still count them.
  - Most ships lost of one type (2026-12-16): per main, alts added up;
    the one exception to the rule above, its months are summed. One row
    per player, with the type lost most often. Without capsules, shuttles,
    corvettes, structures and deployables; a type the SDE does not know
    does not count.
  - Biggest purchase and sale: the largest single purchase or sale (see
    Trade) per character (quantity × price, as booked). The item comes from
    the text corptools writes into the entry's reason
    ("<quantity>x <item> @ <price> ISK") when it matched ESI's
    transactions; a sale without it shows only the amount. Both are in the
    ranking, with icon and quantity (2026-12-17). One journal entry counts,
    so an order filled in parts is not added up.
  - Ratting records (2026-12-14), each with its day (item_id = day of the
    month), a tie keeps the earlier day:
    - Most NPCs in a day: `CharacterBountyStat` kills per day (EVE time),
      all alts of a main added up, stored on the main.
    - Biggest tick, by kills and by ISK, per character: a tick is one
      bounty payout (`bounty_prizes` entry); its ISK leaves out the ESS
      share (`ess_escrow_transfer`, booked later on its own).

## Production

- The user runs every production command; there is no access from a
  session. Production installs a release with
  `pip install git+...@v<version>`, so it only gets what `/push` tagged.
- The installation and the first run are documented in the README (no
  separate rollout file). Older months are built with the management
  command `eos_wrapped_backfill`, not a shell one-liner.

## Story mode

- Full-screen slides in the style of Spotify Wrapped in front of the
  review's cards. They have a look of their own (gradients, large type,
  a fade-in) - a deliberate exception to "No custom theme" in `CLAUDE.md`,
  limited to the overlay: every rule in `story.css` is scoped to
  `.eos-wrapped-story`, the rest of the page stays Alliance Auth standard.
  The mechanics are Bootstrap's (fullscreen modal, carousel), which bring
  keyboard, swipe and focus handling and drop their transitions under
  `prefers-reduced-motion`; the fade-in only runs without it.
- One slide per card with data, built from the same cards as the page, so
  a new card gets its slide on its own; an intro (portrait, picture of
  its own: `intro-<year>.webp`, 16:9, and `intro-portrait-<year>.webp`,
  9:16, on an upright screen) before, an end slide after. The 16:9 one
  stays at 4K for large screens, compressed but not scaled down
  (2026-12-16).
- Cards and slides carry the colour of their theme, as in the ranking
  (2026-12-17), "General" in grey; intro and end slide belong to no theme.
  They stand in the order of the ranking too, as do the rows of *Highlights*,
  which stays first (2026-12-17).
- An icon with a tooltip, no text, beside the values of one character, on
  cards, ranking and slides (2026-12-17). In the ranking every other card has
  one for all characters together; on cards and slides those carry none.
- Quiz before the PvP slide (2026-12-17): three comparable ships, the solution
  after one click either way, so nobody gets stuck.
- Pilot title on the end slide (2026-12-17): the category with the best place
  in the ranking decides, a tie goes to the first in `THEMES`. The names are
  the game's own titles (`TITLES` in `review.py`). Their translations come
  from `characterTitles.jsonl` of CCP's static data (de, es, fr, ko, ru, zh);
  it has no Italian, which keeps the English name. The file does not say what
  a title is earned for: the assignment is ours.
- No music (2026-12-17).
- The biggest kill stands on the highlights and on the PvP slide
  (2026-12-16): shown twice on purpose, moving it was offered and not
  chosen.
- Starts on its own on the first visit of a page in a browser
  (`localStorage`), afterwards with "Play story"; "Skip" ends it at any
  time. On the own page and on shared pages alike. `?story=1` starts it on
  every visit, for links posted in Discord.
- The dashboard leads to the story with the year's wide banner, above every
  other widget. The upright intro picture with text beside it was built,
  looked at and rejected.

## Later

- Nothing that has no data for 2026 and would have to be recorded from now
  on (user, 2026-12-16). Dropped for that: the longest trained skills
  (corptools keeps the current queue only, and ESI has no history of
  completed skills either, checked 2026-12-16), logins and LP
  (current values only).
- Signature scans need a counter per character in eos_sig_checker, which
  deletes signatures after two days and keeps only `last_checked_by`.
