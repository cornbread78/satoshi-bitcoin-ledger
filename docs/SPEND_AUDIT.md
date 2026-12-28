# Which rewards moved?

The [spend ledger](../data/spent_rewards_audit.csv) traces 58 mining rewards worth 2,900 BTC to 45 distinct first spends. I count a reward as spent when a transaction consumes the original coinbase output. Several rewards can move together in the same transaction.

**Verification scope.** The verifier checks input links through height 55,000 against SQLite and reconciles later spends with the archived December 2026 evidence. Independent confirmation of later spends and unspent outputs requires [later chain data](LIMITS_AND_SENSITIVITY.md).

| Population | Rewards | Documented A | Plausible B | Likely external C | Unresolved D |
|---|---:|---:|---:|---:|---:|
| HIGH and MED | 34 | 6 | 14 | 13 | 1 |
| Borderline | 9 | 0 | 0 | 9 | 0 |
| BenSig exclusions | 15 | 0 | 0 | 15 | 0 |
| **Total** | **58** | **6** | **14** | **37** | **1** |

The main balance already excludes all 34 spent outputs, so removing the 13 likely external rewards from the mining estimate would reduce gross subsidies by 650 BTC without changing the unspent total. The other 24 likely external rewards fall outside the main set.

## A. Six rewards funded ten transactions in 2009

The tables follow the money in chronological order, which is why transaction S14 appears before S09.

On January 12, Satoshi spent the 50 BTC reward from block 9 in block 170, sending 10 BTC to Hal Finney and returning 40 BTC to the original mining key. Each of the next four transactions spent output 1 of the previous transaction. Following that change gives the full sequence.

**40 -> 30 -> 29 -> 28 -> 18 BTC**

| ID | Block | Input | Sent BTC | Remaining change BTC |
|---|---:|---|---:|---:|
| S01 | 170 | Reward 9 | 10 to Finney | 40 |
| S02 | 181 | S01 output 1 | 10 | 30 |
| S03 | 182 | S02 output 1 | 1 | 29 |
| S04 | 183 | S03 output 1 | 1 | 28 |
| S05 | 248 | S04 output 1 | 10 | 18 |

The four payments after Finney's went to unidentified recipients and totaled 22 BTC. The 40, 30, 29 and 28 BTC balances each include the coins that carried forward to the next transaction, so adding them would count the same funds several times. The final 18 BTC remained unspent on December 27, 2026.

| ID | Block | Reward or input | Destination | Change or intermediate |
|---|---:|---|---|---|
| S06 | 524 | 286 | Dustin Trammell, 25 BTC | 25 BTC |
| S07 | 2,616 | 2,459 and 2,485 | Nicholas Bohm, 100 BTC | None |
| S08 | 2,754 | 688 | Single intermediate output | 50 BTC reused in S14 |
| S14 | 2,915 | S08 output 0 | Nicholas Bohm, 19.01 BTC | 30.99 BTC |
| S09 | 11,408 | 5,326 | Mike Hearn, 50 BTC | None |

Of the two equal outputs in S06, the second paid the original mining key. S07 and S14 paid the same destination, linking both payments to Bohm. Whatever the original purpose of S08, S14 spent its entire output. In the same block as S09, S10 returned Hearn's separate 32.51 BTC test payment from block 11,395 without drawing on any of the six mining rewards.

The chain records the scripts and amounts. I identified recipients by matching payment amounts and timing to historical accounts, including [Finney's recollection](https://bitcointalk.org/index.php?topic=155054.0).

**300 BTC = 204.01 BTC to four named recipients + 22 BTC to unidentified outputs + 73.99 BTC in inferred change.** I track the three unspent change outputs (S05:1, S06:1 and S14:1) separately because their original rewards had already been spent.

### Block 496, where two payments met

On January 14, transaction `a3b0e9e7cddbbe78270fa4182a7675ff00b92872d8df7d14265a2b1e379a9d33` combined two of the four unidentified January 12 payments with a mining reward. The 1 BTC from #183 (S04 output 0) passed through #187. The 10 BTC from #248 (S05 output 0) went straight to #496. The third input was the 50 BTC reward from #360.

SQLite establishes all three input links. Inspection of the full transaction on the chain shows **one 61 BTC output**. The database omits ordinary transaction outputs, so it cannot establish that amount on its own.

### Fees in 2009

The [2009 transaction register](../data/payments_2009_all.csv) lists all 219 ordinary transactions. Only eight blocks collected fees that year. Four were in the main set (#2,817, #19,863, #23,079 and #28,507), and all four rewards remained unspent.

Three linked self-transfers in #2,817 paid **1 + 1 + 0.01 = 2.01 BTC** in fees. The second and third transactions each spent both outputs of the preceding transaction. SQLite records those links and the total fee in the coinbase. The individual fees require the full transactions.

## B. Four plausible transfers in 2010

| ID | UTC date and time | Block | Source heights | BTC |
|---|---|---:|---|---:|
| S11 | May 17 22:04:33 | 56,173 | 1,760, 3,479, 9,443, 9,925, 10,645, 14,450, 15,817, 19,093, 23,014, 28,593 | 500 |
| S12 | May 17 23:07:58 | 56,180 | 877 and 15,625 | 100 |
| S13 | July 23 03:17:33 | 69,714 | 29,097 | 50 |
| S15 | July 23 04:12:49 | 69,719 | 18,522 | 50 |

The May transfers took place 63 minutes and 25 seconds apart. All 12 funding transaction IDs end in `ff` and rank in the top 18 of 22,368 when sorted by reversed bytes, largest first. That concentration is consistent with automatic coin selection by a single wallet. S11 also ties block 14,450, an addition to the BenSig list, to nine rewards already on it.

The 500 BTC moved again in block 56,340 and joined a 9,000 BTC transaction in block 59,987. The 100 BTC reached the early Bitcoin Faucet in block 65,541 on July 11, but that later transfer leaves the identity of the May recipient open.

The July transactions came 55 minutes and 16 seconds apart and shared neither an input nor a destination. Each created a single 50 BTC output that remained unspent at the December 27 check. Block 18,522 is the weakest match because its counter fits the local sequence but byte 79 is only 40. Moving it to the unresolved category would lower the plausible total to 650 BTC. The full 700 BTC measures gross movement and could include transfers between the sender's own keys.

## C. Why 37 rewards look external

When someone spends a reward alongside many rewards outside all five lanes, another miner is a plausible explanation. This common-input heuristic can fail when keys change hands, a custodian combines funds or multiple parties construct a transaction together.

All 13 main-set C rewards, eight borderline rewards and ten excluded rewards moved alongside rewards from outside the lanes. Block 2,577 follows the fitted counter closely, yet 160 other inputs in its first spend came from outside the lanes. Block 53,003, the only spring addition that moved, fits an ordinary mining sequence and joined a batch of 28 inputs in block 54,214. Sixteen other rewards in that batch came from outside the lanes.

Of the six remaining C cases, block 53,734 fits another counter sequence and its output joined an outside-lane consolidation one hop later. Block 44,838 had a counter of 59 against an estimate near 634, leaving the four December transfers below.

### December 5 to 7, 2026

Arkham briefly attributed block 30,178 to Satoshi before revising the label that a Polymarket contract relied on. Over three days, four December 2009 rewards from Ben Sigman's list moved in transactions with the same structure. Each combined one reward with three or four small additional inputs and paid a single P2WSH output.

| Reward | Spent UTC | Lane | Counter | Height - extraNonce | Reason for exclusion |
|---:|---|---|---:|---:|---|
| 30,178 | Dec 5 | S5 | 123 | 30,055 | Inactive |
| 30,150 | Dec 5 | S3 | 93 | 30,057 | Inactive |
| 30,169 | Dec 6 | S2 | 113 | 30,056 | Counter mismatch |
| 30,250 | Dec 7 | S4 | 195 | 30,055 | Inactive |

Subtracting extraNonce from height gives nearly the same result for all four blocks, consistent with a different miner's counter steadily advancing. The last accepted S5 block dates to June 25, 2009, nearly six months before block 30,178 on December 18. Its counter also jumped above the readings of 55 and 85 at the surrounding accepted blocks, 30,177 and 30,181. I tested these exclusions after the transfers became public, using only mining data to classify the blocks.

Block 3,654, spent on May 20, 2020, is one of 16 controls recorded separately in the summary. Its nonce landed in S3, but its counter broke the sequence (2,367 -> 477 -> 2,372). The 58 audited rewards exclude these controls.

## D. Block 48,395 remains unresolved

On June 7, 2011, this reward funded two outputs worth 34 BTC and 16 BTC in block 129,132. The 16 moved at 129,139, while the likely 34 BTC change joined a 1 BTC input at 129,655. Both the spend date and the low value of byte 79 (4) point to another miner. I left the reward unresolved because its counter of 916 fits between 854 and 978 and the first spend contains no competing reward. I found no convincing Satoshi spend after July 2010 in these sets.

## Reward register

Each row represents a 50 BTC reward and gives the UTC date of its first spend. Repeated transaction prefixes show which rewards moved together. The last column counts other rewards in the same transaction mined outside all five lanes through height 55,000. The CSV lists full transaction IDs and separates later rewards from unmatched inputs. Its counter estimates use nearby HIGH points, excluding the audited rewards and extrapolating at run boundaries.

### A. Documented

| Reward | Set | First spend | Transaction prefix | Inputs | Other inputs outside five lanes |
|---:|---|---|---|---:|---:|
| 9 | main | 2009-01-12 | `f4184fc59640` | 1 | 0 |
| 286 | main | 2009-01-15 | `d71fd2f64c0b` | 1 | 0 |
| 2,459 | main | 2009-02-01 | `7d73200eac9b` | 2 | 0 |
| 2,485 | main | 2009-02-01 | `7d73200eac9b` | 2 | 0 |
| 688 | main | 2009-02-02 | `4b96658d39f7` | 1 | 0 |
| 5,326 | main | 2009-04-18 | `ea84d39ef6f7` | 1 | 0 |

### B. Plausible

| Reward | Set | First spend | Transaction prefix | Inputs | Other inputs outside five lanes |
|---:|---|---|---|---:|---:|
| 1,760 | main | 2010-05-17 | `499d0f5d4528` | 10 | 0 |
| 3,479 | main | 2010-05-17 | `499d0f5d4528` | 10 | 0 |
| 9,443 | main | 2010-05-17 | `499d0f5d4528` | 10 | 0 |
| 9,925 | main | 2010-05-17 | `499d0f5d4528` | 10 | 0 |
| 10,645 | main | 2010-05-17 | `499d0f5d4528` | 10 | 0 |
| 14,450 | main | 2010-05-17 | `499d0f5d4528` | 10 | 0 |
| 15,817 | main | 2010-05-17 | `499d0f5d4528` | 10 | 0 |
| 19,093 | main | 2010-05-17 | `499d0f5d4528` | 10 | 0 |
| 23,014 | main | 2010-05-17 | `499d0f5d4528` | 10 | 0 |
| 28,593 | main | 2010-05-17 | `499d0f5d4528` | 10 | 0 |
| 877 | main | 2010-05-17 | `028ad2c83616` | 2 | 0 |
| 15,625 | main | 2010-05-17 | `028ad2c83616` | 2 | 0 |
| 29,097 | main | 2010-07-23 | `d3b94dcede3c` | 1 | 0 |
| 18,522 | main | 2010-07-23 | `b98eabc10cf2` | 1 | 0 |

### C. Likely external

| Reward | Set | First spend | Transaction prefix | Inputs | Other inputs outside five lanes |
|---:|---|---|---|---:|---:|
| 17,904 | main | 2009-06-25 | `1e17fceec98e` | 20 | 16 |
| 25,051 | borderline | 2009-10-18 | `668dbd88e917` | 7 | 5 |
| 25,163 | main | 2009-10-22 | `1aae9d58e882` | 40 | 32 |
| 25,593 | main | 2009-10-24 | `5d7932705411` | 7 | 4 |
| 35,503 | borderline | 2010-01-25 | `59b35e3a7854` | 45 | 30 |
| 35,516 | borderline | 2010-01-25 | `59b35e3a7854` | 45 | 30 |
| 34,934 | main | 2010-02-10 | `615547199ad7` | 200 | 161 |
| 44,146 | borderline | 2010-03-19 | `2938c75f2a4b` | 33 | 24 |
| 48,306 | borderline | 2010-04-02 | `44fb2e21ceb1` | 2 | 1 |
| 49,174 | excluded | 2010-04-25 | `c2a9e7f555f9` | 33 | 24 |
| 53,734 | borderline | 2010-05-01 | `03722753e03a` | 1 | 0 |
| 53,003 | main | 2010-05-03 | `49b3661f472d` | 28 | 16 |
| 24,504 | main | 2010-07-21 | `66829539576d` | 40 | 32 |
| 26,679 | main | 2010-07-31 | `9111774f9f21` | 20 | 14 |
| 24,372 | main | 2010-09-28 | `aaaa2ef07c4a` | 901 | 718 |
| 43,565 | borderline | 2011-06-02 | `a4480d43750a` | 21 | 15 |
| 2,577 | main | 2011-06-02 | `29591d211054` | 205 | 160 |
| 48,438 | main | 2011-06-13 | `4885ddf124a0` | 478 | 318 |
| 39,657 | borderline | 2011-06-16 | `acb98dddc949` | 49 | 28 |
| 53,412 | borderline | 2011-07-11 | `1ba42fcee613` | 4 | 3 |
| 26,253 | main | 2011-09-08 | `ea765bc97657` | 21 | 16 |
| 25,594 | main | 2011-11-14 | `db1d389fa6b1` | 86 | 67 |
| 20,448 | main | 2011-11-17 | `bf5d7b6ef1ef` | 86 | 62 |
| 37,764 | excluded | 2013-11-19 | `8abde2a358ca` | 11 | 7 |
| 49,958 | excluded | 2016-06-12 | `d6e8d9348ebd` | 23 | 16 |
| 48,277 | excluded | 2016-12-27 | `3d9ffe4f8477` | 20 | 14 |
| 46,844 | excluded | 2017-01-04 | `4dcc0f56c1be` | 21 | 15 |
| 39,647 | excluded | 2017-05-24 | `d95a53ceb013` | 60 | 47 |
| 44,838 | excluded | 2017-08-08 | `16dbad11f2d1` | 1 | 0 |
| 37,808 | excluded | 2017-08-12 | `3e60741b3b2a` | 40 | 30 |
| 35,573 | excluded | 2017-11-03 | `907bc01510f1` | 86 | 49 |
| 35,599 | excluded | 2017-11-03 | `907bc01510f1` | 86 | 49 |
| 34,813 | excluded | 2017-12-07 | `2efb698e61a9` | 81 | 60 |
| 30,178 | excluded | 2026-12-05 | `31fa458a6a5a` | 5 | 0 |
| 30,150 | excluded | 2026-12-05 | `5dddee8cd4d1` | 5 | 0 |
| 30,169 | excluded | 2026-12-06 | `efabbe7eb604` | 4 | 0 |
| 30,250 | excluded | 2026-12-07 | `82945ecd578d` | 4 | 0 |

### D. Unresolved

| Reward | Set | First spend | Transaction prefix | Inputs | Other inputs outside five lanes |
|---:|---|---|---|---:|---:|
| 48,395 | main | 2011-06-07 | `5e547c7dcebd` | 1 | 0 |

The [summary](../data/satoshi_summary_exact.json) stores all 15 transfers under `evidence.series`, with enough detail to reserialize 13 transactions. For S10 and S14, the verifier checks the input links and committed transaction IDs against SQLite and uses the recorded output amounts.
