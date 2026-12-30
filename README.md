# Satoshi Blockchain Activity

This open-source forensic reference traces Satoshi Nakamoto's on-chain Bitcoin activity across the network's first 55,001 blocks. It covers every block I linked to the Patoshi mining pattern, the early spends and their change trails, the major false alarms and the full timeline of the five mining lanes through May 2010.

Rebuilding the ledger from Block #0 puts my estimate of Satoshi's unspent original mining rewards at **1,116,702.49 BTC across 22,334 blocks**. At $47,975 per BTC on December 29, 2026, that's about **$53.6 billion**.

That's **20,800 BTC more (about $1 billion)** than I get from [Ben Sigman's public list](https://github.com/bensig/patoshi-addresses/blob/414637ce52aa4819926bf1934b2235ed182a0280/patoshi_pubkeys_COMPLETE.csv) and over 20,000 BTC above [Arkham's published balance](https://arkm.com/announcements/update-100-billion-in-satoshi-nakamotos-holdings-now-on-arkham) of 1.096 million BTC.

![Satoshi Nakamoto's Five Mining Lanes (Blocks 0 to 55,000)](assets/satoshi_mining_lanes_5x2.png)

Open the [Interactive Browser Explorer](explorer/index.html) directly in any browser after downloading the repository. It runs offline with no dependencies or network calls. Search all 55,001 heights, compare Block #30,178 with #9, filter the 22,430 ledger rows or the 52 disputed exclusions, and follow Hal Finney's payment and the shutdown of all five mining lanes.

You can also [verify the ledger offline](#verify-it-yourself-in-2-seconds) in about 2.4 seconds.

## Why This Repository Exists

On December 5, 2026, a 17-year-old address moved 50 BTC mined in Block #30,178. Arkham briefly labeled it as Satoshi's, moving the odds on a Polymarket contract with over $24 million in trading volume. Arkham later reclassified the address as an early miner's.

Something similar happened on May 20, 2020, when someone spent the reward from Block #3,654, mined in February 2009. Bitcoin fell 5% to 7% within an hour of the transfer. In both cases, anyone could see the coins move. Checking the evidence behind the attribution took considerably more work.

[Sergio Lerner](https://bitslog.com/2013/04/17/the-well-deserved-fortune-of-satoshi-nakamoto/) mapped the early mining pattern and [credited Kim Nilsson](https://bitslog.com/2020/08/22/the-patoshi-mining-machine/) with identifying the nonce boundaries. In 2020, [Whale Alert](https://whale-alert.medium.com/the-satoshi-fortune-e49cf73f9a9b) estimated that 1.123 million BTC remained unspent, without publishing a block or address list. I couldn't find an open-source ledger that let anyone reproduce the full mining history through May 2010 block by block and follow every early spend.

In [janoside/btc-rpc-explorer#465](https://github.com/janoside/btc-rpc-explorer/discussions/465), Sergio Lerner explained in 2022 that older Patoshi classifiers used an unspent coinbase as a tiebreaker on doubtful blocks. That helps explain how a long-dormant reward like #30,178 could make a public list. I rebuilt the ledger from 2009 and 2010 mining data alone so I could check spending independently.

**Where the public list ends**

```text
Standard public list (BenSig)    21,953 blocks | stops at #49,973 | 1,095,902.49 BTC unspent
This open-source ledger          22,368 blocks | runs to #54,316  | 1,116,702.49 BTC unspent (+20,800 BTC / ~$1B)
```

**An independent check on the spring 2010 blocks**

I selected the candidates between #49,974 and #54,316 using only the 2010 mining data, then checked which rewards had moved by December 19, 2026.

```text
350 spring 2010 candidate blocks       1 spent / 349 unspent  (0.3% spent)
All other 3,993 blocks            3,366 spent / 627 unspent (84.3% spent)
```

**The December 5, 2026 false alarm**

Block #30,178 fell in a lane Satoshi had stopped using nearly six months earlier. Its counter also overshot both of the surrounding matches.

```text
Satoshi's Lane 5 last seen         June 25, 2009 (#18,004)
Block #30,178 mined in Lane 5      December 18, 2009 (nearly 6 months later)
Neighboring extraNonce counters    55 -> 123 -> 85 (blocks #30,177, #30,178, #30,181)
```

## Key Findings

| Finding | What the ledger shows |
|---|---|
| **Unspent original rewards** | At the December 19, 2026 census, **22,334 × 50 BTC + 2.49 BTC in fees = 1,116,702.49 BTC**. The fees came from #2,817 (2.01 BTC), #19,863 (0.14), #23,079 (0.12) and #28,507 (0.22). |
| **2009 fees** | Only eight blocks collected fees in 2009. Four belonged to the main set and all four rewards remained unspent. Three linked self-transfers paid the 2.01 BTC in #2,817 (1 + 1 + 0.01 BTC). |
| **Coinbase keys** | [verify.py](verify.py) checks all 55,001 bare P2PK coinbase outputs offline. Each used a distinct public key. |
| **729 differences from BenSig** | Starting from 21,953 blocks, 572 additions and 157 removals give a net **+415 mined** (+20,750 BTC). One fewer reward was spent, bringing the difference to **+416 unspent** (+20,800 BTC, about $1 billion on December 29). |
| **Spring 2010** | After a 6.5-day pause, the pattern returned for eight runs from #50,878 to #54,316. Only **#53,003** moved. It barely qualified as MED at the edge of a run. Eight calendar days later, a 28-input transaction in #54,214 spent it alongside rewards from 16 blocks outside the lanes. **None of the other 349 rewards moved.** |
| **222 earlier additions** | Of these, 13 were spent. Block #14,450 went into the same 500 BTC transaction as nine BenSig rewards on May 17, 2010. |
| **Likely false positives** | Of the 157 removals, 15 (9.6%) were spent, including all four that moved December 5 to 7, 2026 (#30,150, #30,169, #30,178 and #30,250). Only 20 of the 21,796 blocks on both lists (0.09%) were spent. |
| **58 rewards in 45 first spends** | The [full audit](docs/SPEND_AUDIT.md) links six rewards to documented payments in 2009 and 14 to four plausible transfers in 2010. Another 37 likely belonged to other miners. Block #48,395, spent in June 2011, remains unresolved. |
| **2009 payments** | Ten transactions account for 300 BTC. Hal Finney, Dustin Trammell, Nicholas Bohm and Mike Hearn received 204.01 BTC combined. Four unidentified outputs on January 12 received 22 BTC, leaving 73.99 BTC in change. Satoshi also returned Hearn's separate 32.51 BTC test payment. |
| **2010 transfers** | The four transfers moved 700 BTC. All 12 coinbase transaction IDs funding the two May 17 transfers end in `ff`, consistent with one wallet selecting the inputs. |
| **Five mining lanes** | Blocks appeared around the clock, with no daily sleep cycle. The miner stepped down production lane by lane in 2009 while difficulty stayed at 1. The pattern's share of blocks fell from 79.7% in January 2009 (2,026 of 2,543) to 8.6% in April 2010 (477 of 5,578). S5 ended June 25, 2009, S4 on August 14 and S3 on October 24. The final S2 (#54,301) and S0 (#54,316) blocks came just 15 blocks apart on May 3, 2010. |

### What happened to the change from the first Bitcoin payment?

> Satoshi sent Hal Finney 10 BTC from Block #9 and spent the change four more times. Following the same coins through all five transactions gives **40 -> 30 -> 29 -> 28 -> 18 BTC**.
>
> Two unidentified January 12 payments later met in Block #496. Transaction `a3b0e9e7...` combined 1 BTC from #183 via #187, 10 BTC from #248 and the 50 BTC reward from #360 into [one 61 BTC output](docs/SPEND_AUDIT.md#block-496-where-two-payments-met).
>
> On December 27, 2026, that last 18 BTC, 25 BTC from #286 and 30.99 BTC from #688 were all still unspent, totaling **73.99 BTC**.

I count each original reward until the first time someone spends it. That leaves three pools outside the balance.

- **Genesis (#0)** has an unspendable 50 BTC reward. The combined index lists 68,143 transactions for the Genesis key and address, with 57.95437964 BTC received after Genesis.
- **The 73.99 BTC in change** came from rewards that had already moved.
- **Later deposits** to unspent reward addresses totaled 8.05023490 BTC, including 4.38 BTC sent to the address for Block #58. Anyone can pay those addresses.

### How I identified the blocks

Every Bitcoin block header records the number that gave the miner a valid hash, known as the **nonce**. Read those four bytes in the order they appear in the header and a pattern emerges. An unusually large share of early blocks falls in five narrow ranges, or lanes, that together cover just 19.1% of the possible values.

Other miners landed in those lanes by chance, so I also checked the **extraNonce**, a counter in the transaction that pays the miner (the coinbase). Plotted over time, the counter rises smoothly across successive blocks until it resets. I used those runs to identify blocks that fit together. The six rewards behind Satoshi's documented 2009 payments tie the pattern to him.

## Verify It Yourself in 2 Seconds

```sh
git clone https://github.com/jconorgrogan/satoshi-bitcoin-ledger.git && cd satoshi-bitcoin-ledger && python3 verify.py
```

**Look for `PASS!` on the last line.** Once you've cloned the repository, [verify.py](verify.py) checks all 10 data files (nine payloads and their checksum manifest) in about 2.4 seconds using only the Python 3.9+ standard library. It makes no network calls unless you pass `--check-rpc`.

It checks all SHA-256 digests and reconstructs the block headers, coinbase transaction IDs, Merkle roots, proof-of-work targets and P2PKH addresses for all 55,001 blocks. It also confirms that all 55,001 public keys are distinct.

The verifier reruns the classifier without spend data, regenerates the 22,430-row ledger byte for byte and reconciles later spending against the December 2026 evidence. It checks the raw reward outpoints, all 52 disputed exclusions and the input links for all 219 ordinary transactions in 2009.

| Command | Result |
|---|---|
| `python3 verify.py` | Run all checks and print the totals. |
| `python3 verify.py --inspect-height 30178` | See why the classifier excluded Block #30,178. |
| `python3 verify.py --show-live` | Print 59 archived API responses after `PASS!` without making network requests. |
| `python3 verify.py --check-rpc http://user:pass@127.0.0.1:8332` | Opt in to a live UTXO check of 20 rewards and three change outputs against Bitcoin Core on loopback only. |
| `python3 verify.py --db /path/to/blocks_0_55000.sqlite` | Use an identical decompressed copy of the database. |

For a separate checksum check, run `(cd data && shasum -a 256 -c SHA256SUMS.txt)`. The manifest includes the uncompressed database, so first run `gzip -dk data/blocks_0_55000.sqlite.gz` if that copy is missing.

## What This Proves

- The first 55,001 headers link back to Genesis and satisfy the proof-of-work targets. The reconstructed coinbases and supplied transaction IDs reproduce the Merkle roots, and the public keys yield the listed addresses.
- Mining data alone reproduces all 127 runs. Joining the dated evidence reproduces all 22,430 ledger rows, including Genesis and 61 borderline cases.
- Reversing the 729 differences reconstructs Ben Sigman's CSV byte for byte against its pinned SHA-256 digest.
- Every balance and spend category reconciles in integer satoshis. The main count includes 22,122 HIGH and 246 MED blocks, of which 34 had spent rewards.

## What This Does Not Prove

The six documented rewards anchor the attribution to Satoshi. The pattern alone cannot establish legal ownership, who holds the private keys today or whether Satoshi mined into other wallets with stock Bitcoin software. Five lanes tell us neither how many physical machines he ran nor why he stopped using them.

I ran the December replay after the transfers became public. Excluding those blocks retrospectively does not establish that the rules would have flagged them before December 5. The December 27 checks covered a sample and specific outputs. Confirming current UTXO status requires newer chain data.

The [sensitivity analysis](docs/LIMITS_AND_SENSITIVITY.md) puts unspent rewards at **1,104,802.49 BTC** for HIGH alone, **1,116,702.49 BTC** for HIGH + MED and **1,119,302.49 BTC** including BORDERLINE.

The [52 unanimous unspent exclusions](data/disputed_exclusions_52.csv) are separate from the borderline rows. Restoring all 52 would add at most **2,600 BTC** to the main estimate.

A separate statistical model gives a conditional 95% interval of **1,113,650 to 1,140,650 BTC** for gross mining subsidies before spending and fees.

## Repository Files & Documentation

Join reward records by block height and follow payments by transaction ID and output index. CSV row counts exclude the header.

| File | Contents |
|---|---|
| [blocks_0_55000.sqlite.gz](data/blocks_0_55000.sqlite.gz) | 55,001 blocks and 16,912 input references for 4,881 non-coinbase transactions. |
| [satoshi_blocks_master.csv.gz](data/satoshi_blocks_master.csv.gz) | 22,430 rows with time, lane, run, counter, nonce bytes, address, reward, classification and spend status. |
| [bensig_reconciliation_diff.csv](data/bensig_reconciliation_diff.csv) | All 729 differences with neighboring counters, classifier decisions and spend evidence. |
| [spent_rewards_audit.csv](data/spent_rewards_audit.csv) | 58 rewards in 45 first spends with grades, co-input counts, transaction IDs and reasons. |
| [additions_audit.csv](data/additions_audit.csv) | 572 additions with slopes, competing sequences and review flags. |
| [satoshi_summary_exact.json](data/satoshi_summary_exact.json) | Hashes, run boundaries, balances, monthly and lane totals, dated evidence, 15 payment records and 16 spend controls. |
| [satoshi_outpoints_pubkeys.csv.gz](data/satoshi_outpoints_pubkeys.csv.gz) | Raw outpoints, public keys, scripts and census status for all 22,430 ledger rows. |
| [disputed_exclusions_52.csv](data/disputed_exclusions_52.csv) | 52 unspent rewards with neighboring counters and reasons for exclusion. |
| [payments_2009_all.csv](data/payments_2009_all.csv) | All 219 ordinary transactions in 2009 and their funding heights. |
| [SHA256SUMS.txt](data/SHA256SUMS.txt) | SHA-256 digests for the other nine files, the decompressed database and the verifier. |
| [explorer/index.html](explorer/index.html) | Offline block search, ledger filters, payment trail and lane timeline. |
| [explorer/ledger_data.js](explorer/ledger_data.js) | Local data for the browser explorer. |
| [assets/satoshi_mining_lanes_5x2.png](assets/satoshi_mining_lanes_5x2.png) | Five mining lanes from Genesis through #55,000. |

- [Methodology and data dictionary](docs/METHODOLOGY.md) explains how to reproduce the mining runs and the BenSig comparison.
- [Spend audit](docs/SPEND_AUDIT.md) traces the payments, change and disputed spends by transaction.
- [Limits and sensitivity](docs/LIMITS_AND_SENSITIVITY.md) shows which assumptions move the estimate and by how much.

## Donations

If you found this research useful, Bitcoin donations are welcome:

`bc1qev5sndfeucetuekdnld5luske42k0jdq09h2qr`

[MIT License](LICENSE) · Conor Grogan, 2026
