# SPDX-FileCopyrightText: 2026-present Adanos <contact@adanos.org>
#
# SPDX-License-Identifier: Apache-2.0

from haystack_integrations.components.tools.adanos import AdanosMarketSentiment

component = AdanosMarketSentiment()
result = component.run(
    operation="trending",
    asset_type="stock",
    source="reddit",
    limit=5,
)

print(result["result"])
