# Change Log

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](http://keepachangelog.com/)
and this project adheres to [Semantic Versioning](http://semver.org/).

## [Unreleased]

## [0.0.47] - 2026-12-18

### Documentation

- The industry cards showed 0 runs and 0 jobs next to a full "Spent on"
  amount: corptools asks ESI for the jobs without `include_completed`, so it
  stores a job only if it is running at one of its fetches. On production it
  had 121,386 of the 269,628 jobs of 2026 whose fee is in the journal. README,
  `docs/DECISIONS.md` and `docs/HANDOVER.md` now say so; the code stays, by
  the user's choice.

## [0.0.46] - 2026-12-18

### Added

- *Data basis* card on the Status page: how much data the running year's
  review was built from - mains and characters, killmails (kills and losses,
  a killmail of several alts once), wallet journal entries and the ISK they
  moved, NPCs killed, mining ledger entries, industry jobs and contracts as
  the review reads them, and assets (blueprints among them, item types),
  market orders and implants. Each build counts its month and stores the
  counts on `SnapshotMonth.sources` (migration 0011), so they survive
  corptools purging the journal; the card adds up the months of the year.
  What is owned is counted by the build of the running month only, as the
  net worth is, because corptools keeps no history of it. `SNAPSHOT_FORMAT`
  is 8: the Status page asks for a rebuild, and until one the card shows a
  dash.

## [0.0.45] - 2026-12-17

### Added

- *Net worth*: what a player owns, all characters together, on a card of the
  review with its categories and most valuable items, on a story slide and in
  the ranking (pilot title "Magnate"). It counts the wallet, the escrow of
  buy orders, and at ESI's average price (the adjusted price where there is
  none) the assets, what open sell orders and outstanding contracts of the
  character hold, and the implants of every clone. PLEX, blueprint copies and
  corporation property stay out. corptools keeps only what is owned now, so
  the value is built with the running month only, and a closed month keeps
  the value of its last build: the review shows the latest month that has
  one, the end of the year once it is over. Without an answer from ESI the
  last value stays. `SNAPSHOT_FORMAT` is 7: the Status page asks for a
  rebuild.

## [0.0.44] - 2026-12-17

### Changed

- The review and its story follow the order of the ranking: PvP, PvE, mining,
  industry, trade, general. The cards had an order of their own, so the same
  theme stood in a different place on each page. *Highlights* stays first, its
  rows in the same order.

## [0.0.43] - 2026-12-17

### Added

- The ranking has a card for the ISK spent on research and copying (with
  invention), as manufacturing and reactions have: the job fees of the
  character wallet, without the industry job tax. It stands on the review too.
  The best place in it earns the pilot title "Head of Intelligence".
- *Research and copying* on the review lists its top blueprints by runs.

### Changed

- Manufacturing, reactions, and research and copying are ranked by the most
  runs of one item instead of all runs: a sum over many different items did not
  say who built the most of something. The months and all characters of a player
  add up; for research and copying the item is the blueprint worked on, for
  invention the one it starts from. The review shows the number first, all runs
  and jobs stay there. Categories ticked under *Public rankings* stay ticked.
  **Needs *Rebuild <year>* once** (`SNAPSHOT_FORMAT` 6): until then research and
  copying has no blueprints.

### Fixed

- Blueprints and reaction formulas had no icon, for example as the biggest sale:
  the image server has none for them under the address used for other items.

## [0.0.42] - 2026-12-17

### Added

- The ranking has cards for the biggest sale and the biggest purchase. They
  were left out until their values had been looked at on production. The best
  places in them earn the pilot titles "Elite Trader" (sale) and "Premium
  Trader" (purchase).
- The biggest sale and purchase show the item's icon and how many were traded
  ("5.000 × Tritanium"; a single one has no number): an amount next to a cheap
  item could not be understood without it. **Needs *Rebuild <year>* once**
  (`SNAPSHOT_FORMAT` 5): until then the item stands there without both.

### Fixed

- Characters went missing from a zKillboard run on one slow answer
  ("HTTPSConnectionPool ... Read timed out"), although zKillboard mostly answers
  a moment later. A request without an answer is now tried a second time after
  ten seconds, an answer may take 60 seconds instead of 30, and a complete run
  tries the characters still missing once more by itself (at most 30, as *Fetch
  missing* does). Only what fails twice is logged. The lock of the run is renewed
  per character, as a batch of slow answers could now outlast it.

## [0.0.41] - 2026-12-17

### Changed

- Industry is split into manufacturing, reactions, and research and copying
  (with invention), each with a card and a slide of its own on the review and a
  ranking by runs. One number for all of them said little: many runs of a copy
  or a reaction hid what somebody builds. Manufacturing and reactions each name
  their own most frequent product, in the ranking with its own runs ("Top:
  Merlin (700 runs)"): next to the number of all runs, the bare name read as if
  they were all of that product. The new categories earn the pilot titles
  "Cloudwright" (reactions) and "Research Assistant" (research and copying).
  **Needs *Rebuild <year>* once** (`SNAPSHOT_FORMAT` 4): until then these cards
  show no runs, jobs or products. *Industry runs* is gone as a category: where
  it was ticked under *Public rankings*, tick the new ones.

## [0.0.40] - 2026-12-17

### Added

- The ranking has a card for the mined volume in m³, next to the mining value:
  the value follows today's prices, the volume shows who mined the most. The
  best place in it earns the pilot title "Moissanite Tunneler". No rebuild
  needed, the snapshots hold the quantities already.
- *Industry runs* in the ranking name the product built most often, with its
  icon: the number alone does not say what somebody builds. Counted in runs,
  main and alts together, manufacturing and reactions; whoever only researches
  or copies has none. No rebuild needed either.

## [0.0.39] - 2026-12-17

### Added

- Every page shows the installed version at the bottom: until now nobody could
  tell from the page which release an instance runs.

## [0.0.38] - 2026-12-17

### Added

- The last slide of the story links to the ranking, and the ranking leads back:
  a note below the banner links to the viewer's own year, for whoever has data.
- *Public rankings* on the Settings page show for each category whether it
  counts a single character or all of them together, with the ranking's icons.

### Changed

- Kills of blues no longer count, in no PvP number: whoever the alliance's
  contact list in aa-contacts gives a standing above 0, and the own alliance.
  A contact for the character goes before one for its corporation, that before
  one for its alliance. Losses and active days stay. ESI has no history of
  standings: those at the time of the build decide. Without aa-contacts only
  the own alliance is left out, and the Status page says so.
  The victim was not stored so far: after `migrate` every kill is fetched once
  more (the Status page asks for the run), then the year needs a rebuild.

### Fixed

- After an update the ranking, and the places on the review page, kept the
  values of the old version for up to 25 hours, while the Status page rightly
  said "No rebuild needed": the snapshots were fine, the cached ranking was
  not. The cache key now carries the version, so the first visit after an
  update computes the ranking again, without a build.

## [0.0.37] - 2026-12-17

### Changed

- "Skill points gained" is the gain of a player's best character, no longer the
  sum of main and alts: the sum ranked who has the most characters. It holds for
  the card, the story and the ranking, with the icon for a single character; the
  table per character still lists all of them. The note "Since the end of ..."
  is about that character only. The ranking follows once it is renewed, by the
  next snapshot build; no rebuild is needed for it.

## [0.0.36] - 2026-12-17

### Added

- A page *Settings* in the navbar, for the permission `view_status`. *Years*
  and *Public rankings* moved there from the Status page, which keeps what runs:
  jobs, months, errors. The alliance is chosen there too, so its entry in the
  admin is gone: one setting, one place.
- "Ansiblex jumps" in the ranking shows the fees paid in brackets. They appear
  once the ranking is renewed, by the next snapshot build.

### Changed

- The ranking lists only players with at least one character in the alliance
  now. Whoever had left since stayed in it until the closed months were built
  again. It is checked on every view; the places move up, also in the story, and
  a kill no longer counts them in its "+N".
- An icon with a tooltip instead of the tag "Single": one figure for the value
  of one character, in the ranking also several figures for all characters
  together. The tooltip opens by keyboard and tap too.

## [0.0.35] - 2026-12-17

### Changed

- "Hide empty categories" on the review page is a switch, on at first, instead
  of a button that loaded the page again: the empty cards are now part of the
  page and fold in and out in place. The number of empty categories and the
  address `?empty=1` are gone. A year without any data no longer offers it.
- The label "Shared" (or "Only you can see this page") stands to the right of
  its button, at the edge of the page.
- "Play story" stands between that switch and the button for sharing.

## [0.0.34] - 2026-12-17

### Fixed

- The mining value was 0 ISK for everyone, so its ranking card stayed empty:
  it read corptools' price table, whose update covers minerals, never ores.
  Every snapshot build now fetches the Jita buy price of each ore mined from
  market.fuzzwork.co.uk into a table of our own (`OrePrice`, migration 0009),
  before the ranking is renewed. When that fails, or nobody in Jita buys the
  ore, the last price stays; an ore that never had one is listed as such.
- "Bought" and the biggest purchase were empty: they read `market_transaction`,
  which holds sales only. Purchases are booked as `market_escrow`. Counted are
  those with the item corptools found for them; the others may be the ISK an
  open buy order holds. So the sum is rather too low than too high.
- ISK earned counted escrow that came back as income (3.0 trillion ISK in 2026
  on production). It no longer does.

All but the mining value need *Rebuild <year>* once; the Status page asks for it.

## [0.0.33] - 2026-12-17

### Added

- A tag "Single" marks the values of one character, the best of a player's:
  biggest kill, loss, purchase, sale and bounty ticks. Everything without it
  adds up main and alts; nothing on the pages told the two apart.
- The story got livelier: the large number counts up, the card's symbol drifts
  behind the slide, and the first figure says the place it holds in the ranking
  ("Place 3 of 214"). A shared review shows these places too. The slides for
  ISK earned, PvP and activity show their twelve months as bars. None of it
  moves for who prefers reduced motion.
- A quiz before the PvP slide: which of three ships of one class and tech level
  was flown most often, counted on kills. Right or wrong, one click brings the
  solution, and the story goes on without one too. A favourite without two
  ships like it (Nyx, Monitor) brings no quiz.
- The last slide sums up the year: portrait, the five categories with the best
  places, and a pilot title for the best of them. The titles are the game's own
  (SDE, `characterTitles`); which category earns which is our choice.
- Insurance payouts on the *PvP* card, spending on manufacturing and reactions
  on *Industry*, and so on their slides: so far only the ranking had them. No
  rebuild needed, the values are in the snapshots.

### Changed

- The cards of the review and their slides carry the colour of their theme, the
  same as in the ranking. The cards had none, and the slides took five colours
  in turn, whatever they were about.
- The *Highlights* and *PvP* slides are set smaller: with everything on them
  they needed scrolling on a laptop.

### Fixed

- On a phone the large number of a slide was cut off at both ends from about a
  hundred billion ISK on.

## [0.0.32] - 2026-12-16

### Added

- Whoever is not among the ten best of a ranking card sees their own row
  below them, with its real place: so far only the best ten learned where
  they stand. Only the viewer sees it, and a card they have no value in
  stays without it. A kill listed under someone else's name counts as the
  viewer's when they were on it.
- The Status page says whether a zKillboard run or a rebuild is needed. Both
  take hours, and after an update nothing told whether the stored data lacked
  something the new version shows. *zKillboard* counts the characters whose
  kills an older version stored without the solo mark and the victim's ship;
  *Snapshots* marks the months an older version built and counts the kills
  that arrived in a month after it was built. The running and the previous
  month raise no alarm, the nightly build renews them. Needs `migrate`
  (0008), which recognises months that already hold everything, so it asks
  for no rebuild of its own; kills that arrived before it are not counted.

### Changed

- The ranking page no longer adds up the whole year on every visit, about
  seven seconds on production, nearly all of it in the database. The values
  of all players are cached and renewed at the end of every snapshot build,
  the only thing that changes them, so normally no visitor waits for them.
  Names, shares and public categories are still read on every visit: a
  review made private is anonymous at once. The mining value follows the
  prices once a day instead of on every visit. Needs a restart of the
  workers: they renew the cache.
- The portraits in the ranking load when they scroll into view, not all
  with the page.

## [0.0.31] - 2026-12-16

### Added

- "Sold" and "Bought" in the ranking, the same sums as on the review's
  *Trade* card: trade had no category at all. Both can be made public on the
  Status page.

### Changed

- The ranking is one collection instead of *Highlights* above *Year totals*:
  where a card stood said how it was counted, not what it was about. The cards
  are sorted by theme (PvP, PvE, mining, industry, trade, general) and their
  headers carry its colour, with a legend on top. The card *Public rankings*
  on the Status page is grouped the same way; what is ticked stays ticked.
- Every ranking card counts all players. The year totals listed only those who
  had shared their review, which next to the records made two rules on one
  page; now whoever has not shared stands there as "Anonymous" too.

## [0.0.30] - 2026-12-16

### Added

- Public ranking categories: the card *Public rankings* on the Status page
  has a checkbox for each of the 22 categories. A ticked one lists every
  player with name and portrait, whether they shared their review or not,
  and always links the kill to zKillboard; before, a category was only as
  complete as the number of players who had shared. It holds for every year
  and is marked "Public" in the ranking. The reviews stay private: whoever
  has not shared is named without a link. Nothing is public after the
  update. Needs `migrate` (0007).

## [0.0.29] - 2026-12-16

### Added

- "Most ships lost of one type" in the ranking's records, the highlights and
  the story: the ship type a player lost most often in the year, main and
  alts together. Each player stands once, with their own type, whatever it
  is. Capsules, shuttles and corvettes do not count, they would lead every
  list; structures and deployables are no ships. The snapshots did not hold
  the losses per ship before, so the year needs a rebuild
  (*Rebuild <year>*) after a zKillboard run that has stored the ships.

## [0.0.28] - 2026-12-16

### Added

- A widget at the top of Alliance Auth's dashboard that starts the story of
  the latest active year, with the year's banner: so far only the
  menu and a posted link led there. It shows for everyone with
  `basic_access` who has data for that year; without data there is no story
  to play.
- A progress bar for the zKillboard run on the Status page, with the
  characters done and the percentage, also while the run is paused, which
  hid the position before. The page refreshes it every 15 seconds by itself
  until the run ends; it moves in steps of 30 characters, the size of a
  batch. Needs `collectstatic`.

## [0.0.27] - 2026-12-16

### Added

- The ranking's year totals have five more cards: Ansiblex jumps, insurance
  payouts, ISK spent on manufacturing, ISK spent on reactions and solo kills.
  The first four read what the snapshots already hold and need no rebuild.
  The ISK of manufacturing and reactions is the fee for starting a job, from
  the character's own wallet: without the materials, the facility tax
  (`industry_job_tax`) and jobs paid by a corporation wallet.
- Solo kills, in the ranking, on the PvP card and in the story, as
  zKillboard marks them: one player on the killmail, the victim a ship other
  than a capsule, shuttle or rookie ship. The mark was not stored before, so
  the next zKillboard run fetches every character from 1 January again once
  and fills it in; the year then needs a rebuild (*Rebuild <year>*). Needs
  `migrate` (0006).

## [0.0.26] - 2026-12-16

### Added

- The PvP slide of the story shows the biggest kill too, with its ship and
  ISK value. It stood under *Highlights* only, and was missed among the PvP
  figures. It shares a line with the favourite ship and weapon, which stood
  below each other: a second large picture would not have fitted on the
  screen. Needs `collectstatic`.

## [0.0.25] - 2026-12-16

### Added

- The story shows the ship of the biggest kill as a large picture, as it does
  the favourite ship. A kill whose ship is not stored shows none.

### Changed

- The intro pictures for 2026 and 2027 are 3840 x 2160 now, about 0.8 MB each.
  They had been scaled down to 1920 x 1080 for a fast start, which made them
  soft on larger screens. Needs `collectstatic`.

## [0.0.24] - 2026-12-16

### Added

- The Ansiblex card lists the favourite routes ("R-ARKN ↔ WT-2J9", both
  directions as one), and the story shows the first. The journal names a gate
  by its structure id only, and corptools knows the names of the alliance's
  own gates and few others (about half of all jumps in 2026), so the jumps on
  no listed route stand below as *Other Ansiblexes* - the list would look
  complete otherwise. Months built before need a rebuild (*Rebuild <year>*
  or `eos_wrapped_backfill`).
- The story shows the icon of the favourite weapon, as it does the ship.

### Changed

- The PvP card no longer shows the favourite ship as a large picture: its
  icon already stands next to its name. The story keeps the large one.

## [0.0.23] - 2026-12-16

### Added

- The ship of the biggest kill and loss, icon and name, links to its
  killmail on zKillboard, in the ranking and in the *Highlights* card of the
  review. In the ranking a kill is linked once any of our players on it has
  shared their review, a loss once its victim has; everything else stays
  without a link, because zKillboard names everyone on the killmail. On the
  own review the link is always there. The snapshot now stores the killmail
  of the biggest loss too, so losses of months built before need a rebuild
  (*Rebuild <year>* or `eos_wrapped_backfill`) to get their link.
- The *Status* page lists the years (built ones, active ones and the running
  one) and opens or closes each of them. Every year could be opened by
  changing the URL, also one without data or not finished yet. Review,
  ranking and sharing of an inactive year now answer 404, except for those
  with the status permission, who can check a year before they open it.
  Closing a year deletes nothing, and the jobs run for it all the same. A new
  year starts closed. Needs `migrate` (0005), which activates 2026.

### Changed

- *Wrapped* in the menu opens the latest active year instead of the running
  one, which on 1 January would have been an empty page.
- New banners for 2026 and 2027 (2000 x 500) in one common look; the one for
  2027 replaces a 998 px wide placeholder that was soft on wide screens.
  Needs `collectstatic`.
- The story's intro has pictures of its own for 2026 and 2027:
  `intro-<year>.webp` (1920 x 1080) and, for phones held upright,
  `intro-portrait-<year>.webp` (756 x 1344). It used to enlarge the flat
  banner over the full screen, which made it soft and cut the lettering off
  at the side. It now shows in full colour, with portrait and name at the
  bottom, where they do not cover the lettering. A year without one shows the
  plain gradient, with both in the middle as before. Needs `collectstatic`.

### Fixed

- The story's slides jerked after every change: the fade-in started only once
  the slide had moved in, so its content vanished, jumped down and came back.
  It now starts together with the movement. Needs `collectstatic`.

### Removed

- The placeholder banners for 2025 and 2028: these years show the normal page
  header until they get a picture of their own.

## [0.0.22] - 2026-12-16

### Changed

- A new 2026 banner (2000 x 750). The story's intro stretches the picture
  over the full screen, where the 640 px of the old one looked soft; the
  taller one is enlarged less. The page still shows it at 4:1. Needs
  `collectstatic`.

## [0.0.21] - 2026-12-16

### Added

- *Fetch missing* on the *Status* page, next to the characters missing: it
  tries the characters the latest zKillboard run left out once more. A run
  skips a character zKillboard cannot answer and did not come back to it
  before the next run, and *Start run* makes every character missing again.
  Each character is tried once, at most 30 per click, without the run's
  pauses: the characters left are the ones that fail, and three failures in
  a row would have kept the others from their turn. Kills of closed months
  show up after *Rebuild <year>*. The workers need a restart (new task
  `fetch_missing`).
- The ranking marks the viewer's own rows with a background and a *You*
  label, so nobody has to search the cards for themselves. A kill listed
  under another player is marked too when the viewer was on it, with the
  label next to the "+N". Only the viewer sees the mark; who has not shared
  stays "Anonymous" in their own row as well, so it shows what others see.

## [0.0.20] - 2026-12-16

### Changed

- The banner takes a third less height: at 2000 x 750 it pushed the content
  far down the page. It is now shown at 4:1 for every year, cut evenly at
  the top and bottom by CSS instead of in the files, because the story's
  intro lays the same picture behind a full screen and needs its height.
  Needs `collectstatic` (`banner.css`).
- A new 2026 banner (2000 x 640) with clean lettering.

## [0.0.19] - 2026-12-16

### Changed

- The ranking's *Biggest kill* shows each kill once: a fleet kill took one
  place per player on it and pushed the others off the list. A "+12" next to
  the name counts the other players on the killmail and lists them in a
  tooltip, also those with a bigger kill of their own; who has not shared
  their review is only counted as "Anonymous". The snapshot stores the
  killmail for this (migration 0004), so months built before need a rebuild
  (*Rebuild <year>* or `eos_wrapped_backfill`); until then their kills stay
  listed per player. Needs `collectstatic` (`ranking.js`).

## [0.0.18] - 2026-12-15

### Added

- Icons on the review and ranking pages: a symbol in every card title, the
  ship next to the biggest kill and loss, and the item next to each row of
  the top lists (ships, weapons, NPCs, ores, products). The ids were in the
  snapshots already, so no rebuild is needed. Rows without a stored type
  (ISK sources, contract types, the biggest purchase and sale) stay without.

## [0.0.17] - 2026-12-15

### Changed

- The biggest kill is now the most valuable *ship*: structures (also
  starbases, sovereignty structures, customs offices and deployables)
  outbid every ship and filled the ranking. Each month stores only one
  biggest kill, so the build leaves them out, not the ranking; review
  page and story show the same kill. The kill count, ISK destroyed and
  the biggest loss are unchanged. Months built before need a rebuild
  (*Rebuild <year>* or `eos_wrapped_backfill`).

## [0.0.16] - 2026-12-15

### Added

- A link to post for everyone: `/eos_wrapped/<year>/` leads each player to
  their own review of that year, without an id in it. `/eos_wrapped/` did
  that already, but always for the running year, so a link posted in
  December would show the empty new year from 1 January on.
- `?story=1` on that link, on `/eos_wrapped/` or on a review page starts the
  story on every visit. Without it the story still starts on its own only on
  the first visit in a browser.

### Fixed

- The README's installation still named the tag `v0.0.14`; it now names
  this version, so a fresh install does not start behind.

## [0.0.15] - 2026-12-15

### Added

- The ranking has a *Highlights* section above the sums: longest streak,
  biggest kill and loss with the ship, and with their day the most NPCs in a
  day, the most NPCs in one tick and the biggest bounty tick. The records came with
  0.0.12 and 0.0.13, but only the review page showed them. The biggest
  purchase and sale stay out until production data confirms them. The
  records rank all players; who has not shared their review shows as
  "Anonymous", without portrait and link. The sums still list only players
  who shared. Needs no migration and no new backfill.

### Fixed

- A shared player without a main character was listed as "None" in the
  ranking, with a broken portrait; the username now stands there, as on the
  review page.

- The README's installation still named the tag `v0.0.13`; it now names
  `v0.0.14`.

## [0.0.14] - 2026-12-15

### Added

- Two buttons on the *Status* page start the jobs by hand, for everyone
  with `view_status`: *Start run* the zKillboard run, *Rebuild <year>* every
  month of the running year (the same months as `eos_wrapped_backfill`).
  Until now that took the admin's periodic tasks or a console. The rebuild
  asks first, because it overwrites closed months: players who left the
  alliance and purged wallet entries are then gone from them. Restart the
  Celery workers on install, they need the new task `build_year`.

### Fixed

- Two snapshot builds at once, for example the nightly one during a
  backfill, could store a month's rows twice and double its sums. All
  builds now share a lock: the second task does nothing, and
  `eos_wrapped_backfill` ends with an error message.

- The README's installation still named the tag `v0.0.7`, so a fresh
  install following it got a release without the highlights and the story
  mode; it now names `v0.0.13`.

## [0.0.13] - 2026-12-14

### Added

- Three ratting highlights, each with its day: the most NPCs killed in one
  day (all alts of a main added up, EVE time), and the biggest tick, once
  by kills and once by ISK. A tick is one bounty payout; its ISK leaves
  out the ESS share, which arrives later as an entry of its own. A tie
  keeps the earlier day. Needs a backfill of the year's months on install.

## [0.0.12] - 2026-12-14

### Added

- The story turns with the mouse wheel and the touchpad, not only with the
  arrows and arrow keys; Bootstrap's carousel ignores the wheel. One
  touchpad swipe fires dozens of wheel events, so a gesture (events less
  than 300 ms apart) turns at most one slide, and the rest of it does not
  scroll the new slide. A slide taller than the window scrolls first: only
  a gesture that starts at its top or bottom turns it. Needs
  `collectstatic` on install.
- Highlights, as a card and as a story slide after the intro: longest
  streak of active days, most active month, biggest kill and loss
  (zKillboard, with the ship) and biggest single purchase and sale on the
  market. They are the largest value of the year, not a sum: the page
  reads them apart from the cards, which add up the months. The streak
  runs across months, so the snapshot now stores each active day, not
  only their number. The market item comes from the text corptools
  writes into a matched transaction; without it the amount shows alone.
  Needs a backfill of the year's months on install.
- The victim's ship is stored per killmail (migration 0003). Killmails
  fetched before had none and would never get it, since a fetch stops at
  what it already has; such rows no longer count as had, so the next run
  fetches each character from the start of the year again once and fills
  them in (`bulk_create` with `update_conflicts` instead of
  `ignore_conflicts`). Nothing is deleted.

### Changed

- Numbers are grouped with dots (1.234.567) in every language; they
  followed the user's language before, which gave commas in English. A
  filter of our own (`dotted`) replaces `floatformat:"0g"` on the review,
  the story, the ranking and the Status page. The Status test now looks
  for the table cell: `1.234` alone also occurred elsewhere on the page
  and passed with commas.

## [0.0.11] - 2026-12-14

### Added

- Banners for 2025, 2027 and 2028, so those years show their own picture
  instead of the plain page header. They are half the resolution of the
  2026 banner (998 px wide instead of 2000) and look softer on wide
  screens; better files are to follow. Needs `collectstatic` on install.
  The test for a year without a banner used 2025 and broke with it; it
  now mocks the missing file, so a banner added later cannot break it.

## [0.0.10] - 2026-12-14

### Added

- A banner above the review and the ranking page. The year is part of the
  picture, so each year has its own file
  (`static/eos_wrapped/banner-<year>.webp`); a year without one shows no
  banner instead of the wrong year. The banner replaces the page header
  ("Wrapped" and the year), which would only repeat it; a year without a
  banner keeps the header. The Status page shows none. Needs
  `collectstatic` on install.
- The review page's header shows the main's portrait, with the logo and
  name of its Corporation and Alliance, from the EVE image server through
  Alliance Auth's `evelinks` filters. A main without an Alliance gets no
  Alliance logo rather than an empty image.
- The PvP card shows the most flown ship as a large render above
  "Favourite ships". The top lists now keep the type id the snapshot
  stores instead of dropping it, which the image server needs.
- The ranking shows a small portrait of each main next to its name.
- Story mode: full-screen slides in front of the review, one per card with
  data, between an intro with the main's portrait and an end slide. Plays
  on the first visit of a page in a browser, then with "Play story";
  "Skip" ends it. Without animation under `prefers-reduced-motion`. Its
  own look is limited to the overlay (`docs/DECISIONS.md`, *Story mode*).
  Needs `collectstatic` on install.

## [0.0.9] - 2026-12-14

### Added

- A *Status* page in the app's navbar for the new permission `view_status`:
  the state of the zKillboard run (running at x of N characters, paused
  until, finished, stopped, aborted), the characters fetched since the
  latest run started and the ones missing, the last errors per character,
  and rows and build time of every month of the year. Before, the run
  could only be followed in the log, and a character without kills looked
  the same as one never fetched.
- Migration 0002: `ZkillCharacter` (last fetch and last error per
  character), `ZkillRun` (one row per run) and `SnapshotMonth` (when a
  month was last built, how many rows).

### Changed

- `fetch_zkill` pauses for ten minutes when zKillboard does not answer
  three characters in a row, then goes on from the first of them; after
  six pauses in a row it stops until the next run. Before, the first such
  streak ended the run until the next night: on 2026-12-14, zKillboard not
  answering for a minute and a half stopped the first production run after
  25 minutes.

## [0.0.8] - 2026-12-14

### Fixed

- `fetch_zkill` no longer runs twice at once. A start by hand, or from the
  admin, while the nightly chain was still running started a second chain,
  doubling the requests to zKillboard until it answered with errors and the
  chains stopped. A lock in the cache, renewed with every batch and released
  by the last one, now turns a second start away; a chain killed by a worker
  restart frees it after an hour.

## [0.0.7] - 2026-12-14

### Added

- `manage.py eos_wrapped_backfill <year>` builds the December before the
  year and every month of the year up to the running one. The nightly
  `build_snapshot` only rebuilds the running and the previous month, so
  after installing, the older months were never built; the December before
  holds the skill total the year's gain is measured from.
- README: installation and the first run.

### Changed

- `fetch_zkill` skips a character zKillboard cannot answer and stops only
  after three failures in a row. Before, the first failure stopped the
  chain: a single character zKillboard always failed on stopped it at the
  same point every night, and every character after it never got kills.
  Three in a row still leave zKillboard alone when it is down.

### Fixed

- The PvP sums (kills, losses, ISK destroyed and lost) were stored with
  the item name "#System": they carry item id 0, and the SDE has a type 0
  of that name. The page did not show it, but the snapshot claimed a type
  the figure has nothing to do with. Rebuild the months with kills to drop
  it from snapshots built before.

## [0.0.6] - 2026-12-14

### Added

- The review page (`basic_access`, menu entry "Wrapped"): one card per
  category with the year's sums and top lists, read from the monthly
  snapshots. Mining is valued at today's corptools `TypePrice` and turned
  into m³ with the type's volume; ores without a price count as 0 ISK and
  are named on the card. The skill gain is the year's last total minus the
  last total before the year, else "since" the first month of the year.
  The favourite time is the weekday and hour with the most active hours,
  shown in EVE time (UTC).
- The owner sees a per-character breakdown on every card that has one;
  PvP, contracts and activity are stored on the main only and have none.
- Sharing (POST, per year): a shared page is visible to everyone with
  `basic_access`, with sums and top lists but no per-character breakdown,
  which would reveal alts. An unshared page of someone else is a 404, not a
  403, so it does not reveal that the player exists.
- Ranking: the ten best shared players per figure (ISK earned, ratting,
  mining value, skill points gained, kills, ISK destroyed, industry runs,
  missions, daily goals, active hours).
- Categories without any value are hidden, so a player who never mined
  does not scroll past a card of zeros; a button at the top shows them.
- Translations: de, es, fr_FR, it_IT, ko_KR, ru, zh_Hans. EVE jargon
  (Character, ISK, Ansiblex, ratting) stays English. `test_translations`
  fails on a missing catalogue, an untranslated entry, a `.mo` older than
  its `.po` and a translated Character.

### Changed

- `gm_cash_transfer` no longer counts as ISK earned or spent, nor as
  activity: ISK a GM hands out or takes back was not made in play, and a
  single refund could top the ranking. Rebuild the affected months to drop
  it from snapshots built before.
- Admin: snapshots (`Stat`) and killmails (`ZkillKill`) are view only.
  The tasks write them, so a hand edit was overwritten by the next run or,
  in a closed month, left a review that no longer matched its sources. A
  share can be deleted, to take it back, but no longer added or changed:
  an admin could share a page in a player's name. The lists skip the full
  row count and load the user in the same query, which production's
  millions of rows need; killmails can be browsed by date.

### Fixed

- Tests no longer write their alliance into the running instance's
  configuration: django-solo caches the singleton in the instance's Redis
  (`SOLO_CACHE`), which the test run shares, so after a test run the
  nightly snapshot read the test alliance and built empty months. Tests
  that touch the configuration now run with `SOLO_CACHE=None`.

## [0.0.5] - 2026-12-14

### Added

- Snapshot category activity: active days, active hours, and active hours
  per weekday and hour (EVE time) for the favourite time. There is no login
  history, so activity is read from what only happens while playing:
  journal spending except the sales tax (charged when an order fills, also
  offline), bounties, mission rewards and daily goals, killmails, industry
  job starts, and mining (date only, so days only). An hour with two alts
  online counts once, so activity is stored on the main.

## [0.0.4] - 2026-12-11

### Added

- Kills and losses from zKillboard (`zkill.py`): one list per character,
  which carries the whole killmail, so ship, weapon, time and value need no
  ESI call per kill. A run looks back a week past the newest stored
  killmail, because killmails reach zKillboard days after the fight, and
  stores all pages at once, so a failed page leaves nothing half-done.
  About one request a second, a project User-Agent, Retry-After honoured.
- Task `fetch_zkill`: a chain of small batches (30 characters, about half a
  minute each), each queuing the next, so zKillboard never keeps more than
  one worker busy; staggered countdowns were left out because Redis holds
  ETA tasks in the worker and delivers them twice past its visibility
  timeout. A zKillboard error ends the chain until the next run. Beat entry
  in the README.
- Snapshot categories PvP: kills, losses, ISK destroyed and lost, and kills
  per ship and per weapon flown. Two alts on one killmail would count it
  twice, so PvP counts once per main via `killmail_id` and is stored on the
  main.

## [0.0.3] - 2026-12-11

### Added

- `build_month(year, month)` (`snapshot.py`) replaces one month's snapshot
  in a single transaction, so a failed run leaves the old month intact and
  other months are never touched. Included are mains with a character in
  the configured alliance now, with all their characters; no alliance
  configured means no one.
- Category ISK earned: positive character journal amounts per ref_type,
  summed in the database; `player_donation` and
  `corporation_account_withdrawal` are left out, since transfers between
  alts would count the same ISK twice.
- Categories ISK spent (negative amounts per ref_type, transfers left out),
  ratting, mission and daily goal ISK (net per character), and the counts
  of missions, daily goals and Ansiblex jumps. All journal metrics come
  from one GROUP BY per month, since the journal is by far the largest
  source (about 1 million rows a month in production).
- Categories mining (quantity per ore type; the page values it at today's
  price), industry (jobs and runs per activity, runs per product of
  manufacturing and reactions; cancelled and reverted jobs produced
  nothing) and contracts (count and ISK per type, finished only). A
  contract between two alts is on both characters, so contracts count once
  per main via `contract_id` and are stored on the main.
- Categories skills (each character's last `total_sp + unallocated_sp` in
  the month, one subquery per character) and NPC kills per type from the
  bounty messages. The year's skill gain needs the last total before the
  year, so the first run has to build December 2025 too.
- Task `build_snapshot`: rebuilds the running and the previous month only -
  ESI delivers late, and older months must keep what corptools may since
  have purged. Beat entry in the README.

## [0.0.2] - 2026-12-11

### Added

- Models and migration 0001: `Stat` (one aggregated value per month, main,
  character, metric and item; value as a whole number), `Share` (one per user
  and year), `ZkillKill` (one row per killmail and character - the main can
  change, so a main counts a killmail once via its distinct killmail ids),
  and `WrappedConfiguration` (django-solo) holding the one alliance whose
  current members are included. Permission `basic_access`. All registered in
  the admin. New dependency `django-solo`, as in eos-tax.

## [0.0.1] - 2026-12-11

### Added

- Project skeleton: package `eos_wrapped`, app config, README, licence.
