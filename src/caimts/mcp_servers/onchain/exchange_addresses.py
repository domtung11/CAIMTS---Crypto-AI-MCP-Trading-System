"""Curated CEX hot-wallet addresses per chain (STORY-003c).

Consumed by `BitqueryProvider` to build the `receiver`/`sender` filter
for exchange-flow queries. Each chain's entry is a list of lowercase
hex addresses (EVM) or base58 addresses (Solana) identified publicly
as belonging to the top spot-exchange hot-wallet clusters.

Sources used to compile this list (all public-web, no scraping):
- Ethereum / EVM L2s: Etherscan label cloud (https://etherscan.io/labelcloud)
  and individual account label pages.
- BNB Smart Chain: BscScan label cloud.
- Solana: SolScan account labels + Arkham Intelligence public labels.

Philosophy: favor accuracy over exhaustiveness. A handful of verified,
high-volume hot wallets gives an excellent directional signal. Adding
cold wallets or deep-custody addresses dilutes signal with long-tail
custody movements that have no short-term price implication. Rotate
this list quarterly or after a major CEX infrastructure change — do
NOT auto-refresh it; silent drift is worse than stale labels.

Chains without verified entries (currently arbitrum, optimism,
avalanche) return `no_address_coverage` from the provider until a
human adds addresses here. That is the right failure mode — never
silently emit zero flows.
"""

from __future__ import annotations

# Lowercase EVM hex addresses, keyed by Bitquery network name.
# (Bitquery uses network names like "ethereum", "bsc", "matic", etc.)
EVM_EXCHANGE_HOTWALLETS: dict[str, list[str]] = {
    "ethereum": [
        # --- Binance (hot wallets 2-20) ---
        "0xd551234ae421e3bcba99a0da6d736074f22192ff",  # Binance 2
        "0x564286362092d8e7936f0549571a803b203aaced",  # Binance 3
        "0x0681d8db095565fe8a346fa0277bffde9c0edbbf",  # Binance 4
        "0xfe9e8709d3215310075d67e3ed32a380ccf451c8",  # Binance 5
        "0x4e9ce36e442e55ecd9025b9a6e0d88485d628a67",  # Binance 6
        "0x28c6c06298d514db089934071355e5743bf21d60",  # Binance 14
        "0x21a31ee1afc51d94c2efccaa2092ad1028285549",  # Binance 15
        "0xdfd5293d8e347dfe59e90efd55b2956a1343963d",  # Binance 16
        "0x56eddb7aa87536c09ccc2793473599fd21a8b17f",  # Binance 17
        "0x9696f59e4d72e237be84ffd425dcad154bf96976",  # Binance 18
        "0xf977814e90da44bfa03b6295a0616a897441acec",  # Binance 8 / 20
        # --- Coinbase ---
        "0x71660c4005ba85c37ccec55d0c4493e66fe775d3",  # Coinbase 1
        "0x503828976d22510aad0201ac7ec88293211d23da",  # Coinbase 2
        "0xddfabcdc4d8ffc6d5beaf154f18b778f892a0740",  # Coinbase 3
        "0x3cd751e6b0078be393132286c442345e5dc49699",  # Coinbase 4
        "0xeb2629a2734e272bcc07bda959863f316f4bd4cf",  # Coinbase 6
        "0xd688aea8f7d450909ade10c47faa95707b0682d9",  # Coinbase 7
        # --- Kraken ---
        "0x267be1c1d684f78cb4f6a176c4911b741e4ffdc0",  # Kraken 2
        "0xa910f92acdaf488fa6ef02174fb86208ad7722ba",  # Kraken 10
        "0x2910543af39aba0cd09dbb2d50200b3e800a63d2",  # Kraken (legacy)
        # --- OKX ---
        "0x6cc5f688a315f3dc28a7781717a9a798a59fda7b",  # OKX
        "0x236f9f97e0e62388479bf9e5ba4889e46b0273c3",  # OKX 2
        "0xa7efae728d2936e78bda97dc267687568dd593f3",  # OKX 3
        # --- Bitfinex ---
        "0x876eabf441b2ee5b5b0554fd502a8e0600950cfa",  # Bitfinex hot wallet
    ],
    "bsc": [
        # --- Binance hot wallets on BSC ---
        "0x8894e0a0c962cb723c1976a4421c95949be2d4e3",  # Binance Hot
        "0xe2fc31f816a9b94326492132018c3aecc4a93ae1",  # Binance Peg Tokens
        "0xdccf3b77da55107280bd850ea519df3705d1a75a",  # Binance BNB Hot
        "0xf977814e90da44bfa03b6295a0616a897441acec",  # Binance (cross-chain)
        "0x3c783c21a0383057d128bae431894a5c19f9cf06",  # Binance 2
    ],
    "matic": [
        # --- Binance on Polygon ---
        "0xe7804c37c13166ff0b37f5ae0bb07a3aebb6e245",  # Binance on Polygon
        "0x28c6c06298d514db089934071355e5743bf21d60",  # Binance (cross-chain)
        "0xf977814e90da44bfa03b6295a0616a897441acec",  # Binance (cross-chain)
    ],
    # Arbitrum, Optimism, Avalanche: populate here once hot-wallet labels
    # are verified via the respective block explorers. Empty list intentionally
    # forces `no_address_coverage` rather than silent zero-flow responses.
    "arbitrum": [],
    "optimism": [],
    "avalanche": [],
}

# Solana uses base58 addresses, not hex. Single flat list — Solana's
# ecosystem has fewer (and more stable) top-CEX hot wallets than EVM.
SOLANA_EXCHANGE_ADDRESSES: list[str] = [
    # Binance
    "5tzFkiKscXHK5ZXCGbXZxdw7gTjjD1mBwuoFbhUvuAi9",
    "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM",
    # Coinbase
    "H8sMJSCQxfKiFTCfDR3DUMLPwcRbM61LGFJ8N4dK3WjS",
    "GJRs4FwHtemZ5ZE9x3FNvJ8TMwitKTh21yxdRPqn7npE",
    # Kraken
    "FWznbcNXWQuHTawe9RxvQ2LdCENssh12dsznf4RiouN5",
    # OKX
    "5VCwKtCXgCJ6kit5FybXjvriW3xELsFDhYrPSqtJNmcD",
]


def addresses_for_network(network: str) -> list[str]:
    """Return the curated address list for a Bitquery `network` name.

    Covers EVM networks (via the EVM_EXCHANGE_HOTWALLETS map) and the
    literal string ``"solana"``. Returns an empty list for any unmapped
    network — the provider translates that into `no_address_coverage`.
    """
    if network == "solana":
        return list(SOLANA_EXCHANGE_ADDRESSES)
    return list(EVM_EXCHANGE_HOTWALLETS.get(network, []))
