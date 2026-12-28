# How the ledger is built

I track each mining reward by its coinbase transaction ID and output index. Every block in this sample paid the entire 50 BTC subsidy and any fees to a single output at index 0. Later payments to the same key have their own transaction IDs, so they never increase the original reward.

## 1. Start with the blocks

Open an uncompressed copy of the database read-only. The `blocks` table covers heights 0 through 55,000 inclusive, with `cb_` fields for the coinbase. Each row in `early_spends` links a previous output to the transaction that spent it. Read `early_spends` in ascending SQLite `rowid` order to recover the transaction order within each block. The first appearance of each spending txid determines its position after the coinbase in the Merkle tree.

At each height, `load_blocks` in [verify.py](../verify.py) reconstructs the block in five steps.

1. Decode the first two pushes in the coinbase input script to recover the compact difficulty field and the little-endian counter, respectively. Preserve the full script, including the newspaper text at Genesis.
2. Serialize the version, null input, script, sequence, single output with its satoshi value and public-key script, and locktime. Apply SHA-256 twice and reverse the bytes to display the coinbase transaction ID.
3. Build the Merkle tree from the coinbase hash followed by each other transaction hash once, in order of first appearance in the input rows. Hash adjacent pairs twice, duplicating the last entry at any level with an odd count above one. A block containing only the coinbase uses its hash as the root.
4. Serialize the 80-byte header using version, previous hash, root, timestamp, compact target and nonce. Check its double SHA-256 against the recorded hash, check the link to the previous header and compare the little-endian hash integer with the target.
5. Start with compact target `0x1d00ffff`. Every 2,016 heights, scale the previous target by elapsed time divided by 14 days. Clamp the time ratio to 1/4 through 4, cap at the proof-of-work limit and round through Bitcoin's compact encoding. Check the stored target at every height.

The replay checks the reconstructed hashes against fixed mainnet checkpoints at Genesis and height 55,000. For each P2PK output it hashes the uncompressed public key with SHA-256 followed by RIPEMD-160, applies mainnet Base58Check encoding and compares the result with `cb_addr`.

All 55,001 coinbases paid bare public keys (P2PK). The verifier extracts the key from each script and counts 55,001 distinct keys across the full sample, including Genesis. No two coinbases reused a key.

The [2009 transaction register](../data/payments_2009_all.csv) covers all 219 ordinary transactions that year. The verifier traces each input to its funding height and checks the links at #496 and #2,817. The [spend audit](SPEND_AUDIT.md) distinguishes those links from amounts that require full transaction bodies.

Changing the Merkle root changes the header hash, so the replay checks that the headers commit to the supplied transaction IDs. Full node validation would also require the ordinary transaction bodies missing from this database. The bundled chain ends at height 55,000.

## 2. Read the mining pattern

Counting from zero, the nonce occupies bytes 76 through 79 of the 80-byte header.

[Sergio Lerner's 2013 plots](https://bitslog.com/2013/04/17/the-well-deserved-fortune-of-satoshi-nakamoto/) showed the repeated rises in extraNonce now known as the Patoshi pattern. In his [later work on nonce ranges](https://bitslog.com/2020/08/22/the-patoshi-mining-machine/), Lerner credited Kim Nilsson with identifying the boundaries. The [documented payments](SPEND_AUDIT.md) connect that pattern to Satoshi.

In a [2022 discussion](https://github.com/janoside/btc-rpc-explorer/discussions/465), Sergio Lerner described how older Patoshi classifiers favored unspent coinbases in doubtful cases. Using dormancy to settle a tie and then citing dormancy as evidence for the selection is circular. I assign each block using mining data first and join the spend records only after the replay.

The classifier uses only height, block time, extraNonce, lane and the last header byte. It derives the lane from serialized bytes `b76` through `b79` using the following calculation.

```text
x    = b76 * 256^3 + b77 * 256^2 + b78 * 256 + b79
lane = floor(x / 163840000)
```

The formula reads the bytes as a big-endian integer, reversing the usual numerical interpretation of the header nonce (^ denotes exponentiation). Each full lane spans 2,500 of the 65,536 possible leading two-byte values. The five lanes together cover about 19.1% of a uniform range, with a gap at S1.

Block 9 illustrates the byte order. Its four bytes (40, 64, 79, 83) put it in S4 with a counter of 52. You can check the result from the repository root with `python3 verify.py --inspect-height 9`.

### Fixed eligibility rules

| Heights inclusive | Eligible lanes | Counter reference ceiling | Additional rule |
|---|---|---:|---|
| 1 to 18,015 | S0, S2, S3, S4, S5 | 2,621 | |
| 18,016 to 21,308 | S0, S2, S3, S4 | 3,276 | |
| 21,309 to 25,023 | S0, S2, S3 | 3,040 | S0 counter at most 255 |
| 25,024 to 25,735 | S0, S2, S3 | 3,040 | |
| 25,736 to 54,316 | S0, S2 | 6,553 | |
| 54,317 to 55,000 | None | | Outside the fitted period |

A trailing extension can exceed the reference ceiling by up to ten counts, while the S0 restriction applies directly to each block. A lane can remain eligible for several blocks after its last match.

### From anchors to runs

The classifier starts with eligible blocks where byte 79 is at least 64 and follows these anchors in height order. It checks large jumps against the next five anchors and looks ahead up to nine anchors after a decline to see whether the counter has restarted. If the counter stays lower, the classifier treats the drop as evidence of a restart. A dip of up to 75 counts can stay in the run if the counter quickly recovers. Nearby counters outside the five lanes help identify competing sequences at the edges.

For each run with at least two anchors, let A be the anchor count, O the count of high-byte blocks outside the five lanes over the same heights and m the number of active lanes at the midpoint. The screening probability is

```text
p = (2500 * m) / (2500 * m + 65536 - 5 * 2500)
```

Keep the run if the upper binomial tail for at least A successes in A + O trials is below 0.001 or O is zero. This test screens sequences already selected for their structure. Merging adjacent runs in the same period when the counter holds steady or rises and the gap is under 36 hours leaves 127 runs.

### Filling gaps

Anchors receive a score of 1. For each remaining eligible block, the classifier compares its counter with the anchors on either side in nearby runs, allowing a wider range around local reversals. A block can extend either end of a run if it falls within three hours and its counter fits the estimated rate of increase. A counter outside the lanes vetoes the extension if it lies in the same direction within 12 heights, three hours and six counts.

The classifier multiplies three factors to get the odds, then calculates the score as `odds / (1 + odds)`. It estimates local activity and byte frequencies in fixed, non-overlapping bins of 500 and 5,000 heights respectively, starting at height 0 but excluding Genesis from both counts.

- **Local activity.** In a 500-height window, estimate the external share e from slots 6 and above, scaled by 65,536 / 50,536 and clipped to 0.02 through 0.98. The prior odds use `(1 - e) / max(0.0001, e * m * 2500 / 65536)`.
- **Byte 79.** Divide 1/256 by the empirical per-byte frequency in its 16-value bin among slots 6 and above in the same 5,000-height window. Each bin starts with half a count.
- **Counter fit.** For an interior span w including both endpoints, use `1 / max(0.004, min(0.85, w / d))`. The divisor d is 80 through counter 50, 400 through 300, then 1,800. Competing sequences and large timing residuals can reduce this factor for low bytes. Extensions use a separate factor with a 0.65 discount.

The minimum scores are 0.90 for HIGH, 0.50 for MED and 0.10 for BORDERLINE. In runs with at most ten counts of anchor jitter, a final ordering check can reject the weaker side of a counter reversal. Anchors take precedence over non-anchors, and the earlier block wins if both anchor status and score match. These scores rank candidates, so a score of 0.90 says nothing about the probability that Satoshi owned the reward.

## 3. Count the outputs

| Lane | HIGH and MED | Last height | Last day UTC |
|---|---:|---:|---|
| S5 | 2,868 | 18,004 | June 25, 2009 |
| S4 | 3,206 | 21,296 | August 14, 2009 |
| S3 | 4,418 | 25,735 | October 24, 2009 |
| S2 | 6,445 | 54,301 | May 3, 2010 |
| S0 | 5,431 | 54,316 | May 3, 2010 |

The pattern accounted for 2,026 of 2,543 non-Genesis blocks in January 2009 (79.7%) and 477 of 5,578 in April 2010 (8.6%). I grouped the blocks by UTC calendar month using their approximate timestamps.

To reproduce the mining estimate from the [master ledger](../data/satoshi_blocks_master.csv.gz), select HIGH and MED using `label`. Tier 0 marks Genesis, Tier 1 identifies the six documented HIGH rewards and Tier 2 contains the remaining HIGH rows. Tier 3 combines MED and BORDERLINE, so selecting by tier alone would include borderline blocks. Tier 4 appears only when inspecting an excluded block. Run 0 indicates no accepted run assignment, and `stripe` identifies the lane.

The `link`, `held_out` and `external_cluster_id` columns record payment evidence, review flags and competing assignments respectively. A cluster ID groups blocks without identifying an owner. The summary shows how these judgments affect the alternate model and screened totals, while the main estimate keeps the original classifications.

After classification, the script joins the December census and checks the spend flags against indexed transactions, balances and total receipts. It sums the original values of the unspent outputs in integer satoshis. The address column gives a readable alias for the public key because early rewards paid the key directly (P2PK). Later payments to its hash (P2PKH) use a different script.

The [outpoint file](../data/satoshi_outpoints_pubkeys.csv.gz) pairs each of the 22,430 ledger rows with its coinbase transaction ID, output index, value, public key and script. The verifier also checks the [52 disputed exclusions](../data/disputed_exclusions_52.csv) against the BenSig differences, census and nearest accepted counters.

The verifier runs offline by default. The optional `--check-rpc http://user:pass@127.0.0.1:8332` asks a local Bitcoin Core node for the current status of 20 sampled rewards and three change outputs. It accepts only loopback endpoints and calls `gettxout` with the mempool excluded. The sample leaves the rest of the census unchecked against the live chain.

### Data Dictionary

| Field or flag | Meaning |
|---|---|
| `pubkey_hex` | Uncompressed public key in the coinbase output, in hexadecimal. |
| `script_pubkey_hex` | Complete locking script in hexadecimal, including the key push and `OP_CHECKSIG`. |
| `script_type` | Locking script type, `p2pk` for every reward here. |
| `census_date` | Date of the recorded spend status (2026-12-19). |
| `funding_heights` | Sorted block heights of the transactions that created each input, separated by semicolons. Repeated heights are retained. |
| `patoshi_input_count` | Number of inputs that directly spend HIGH or MED coinbase outputs. Later change spends do not count. |
| `exclusion_reason` | Rule that rejected the block. The disputed rows use `off_EN_track` for a failed extraNonce fit. |
| `raw_spend` | 1 if the bundled `early_spends` table records the spend. A 0 allows for later spending. |
| `extended_spend_index` | Source for spends recorded in the extended index beyond height 55,000. |
| `atlas_run` | Run identifier from the comparison atlas, when available. The replay assigns its own `run_id`. |
| `co_OUT` | Count of other coinbase inputs outside the five lanes in the same spend, including indexed heights through 100,000. |
| `held_out` | 1 for a competing cluster assignment or a spend flagged for review. Screened totals omit these rows. The main estimate retains them. |
| `external_cluster_id` | Identifier grouping blocks assigned to a competing mining sequence. It gives no owner identity. |
| `noncanonical_spend` | Review flag in the additions audit for a spend outside its reference payment set. It makes no claim about transaction validity. |

## 4. Reconstruct Ben Sigman's list

The [pinned BenSig file](https://github.com/bensig/patoshi-addresses/blob/414637ce52aa4819926bf1934b2235ed182a0280/patoshi_pubkeys_COMPLETE.csv) contains 21,953 distinct heights and keys. To reconstruct it offline, take HIGH and MED heights, subtract the 572 additions and restore the 157 removals. Extract each public key and value from SQLite, sort by height and serialize with the original CSV header. The SHA-256 must be `f649579e286085325a881bec1168e88bbb6f5d67e10b7ef8cb5c65e916a34a2e`.

| Group | Mined | Spent | Unspent |
|---|---:|---:|---:|
| Shared | 21,796 | 20 | 21,776 |
| BenSig only | 157 | 15 | 142 |
| Added through 49,973 | 222 | 13 | 209 |
| Added after 49,973 | 350 | 1 | 349 |
| BenSig total | 21,953 | 35 | 21,918 |
| Main total | 22,368 | 34 | 22,334 |
| Difference | +415 | -1 | +416 |

Both lists include the four fee-bearing rewards, so every difference is a 50 BTC output. The mined difference of 20,750 BTC rises to 20,800 BTC unspent because the main set has one fewer spent reward. Of the 157 removals, 92 failed the counter check, 33 scored as borderline, 27 fell in inactive lanes, four failed the ordering check and one had a nonce outside the five lanes.

The [difference table](../data/bensig_reconciliation_diff.csv) gives the nearest neighbors in the main set and reports counter residuals wherever both neighbors allow interpolation within a run. To check for competing sequences, the [additions table](../data/additions_audit.csv) lists blocks outside the lanes within 100 heights where the number of prior transactions minus extraNonce agrees within two counts. Its co-input count includes indexed rewards through height 100,000, while the spend table reports later rewards separately.

## 5. Other estimates

[Arkham's February 2025 announcement](https://arkm.com/announcements/update-100-billion-in-satoshi-nakamotos-holdings-now-on-arkham) reported 1,096,354 BTC across about 22,000 addresses. [Whale Alert's July 2020 analysis](https://whale-alert.medium.com/the-satoshi-fortune-e49cf73f9a9b) reported 22,503 blocks and 1,122,693 BTC unspent after adjustments for suspected false positives and spending. Neither publication included a dated list of heights I could compare block by block. The accounting also matters here. An address balance can include later deposits and change, while this ledger removes the full original reward as soon as someone spends it.

For the evidence behind individual transactions, see the [spend audit](SPEND_AUDIT.md). The [sensitivity analysis](LIMITS_AND_SENSITIVITY.md) explains how changing the rules changes the answer.
