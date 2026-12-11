const PRL_SAMPLE = {
  "schema_version": "3.0",
  "accounts": [
    {
      "account_id": "PRIORITY",
      "category": "tax_deferred",
      "lots": [
        {
          "lot_id": "P1",
          "ticker": "AAA",
          "shares": "2",
          "price": "10",
          "cost_basis_per_share": "4",
          "holding_period": "long_term",
          "asset_class": "equity"
        }
      ]
    },
    {
      "account_id": "TAXABLE",
      "category": "taxable",
      "lots": [
        {
          "lot_id": "L1",
          "ticker": "AAA",
          "shares": "2",
          "price": "10",
          "cost_basis_per_share": "12",
          "holding_period": "long_term",
          "asset_class": "equity"
        },
        {
          "lot_id": "L2",
          "ticker": "AAA",
          "shares": "3",
          "price": "10",
          "cost_basis_per_share": "9",
          "holding_period": "long_term",
          "asset_class": "equity"
        },
        {
          "lot_id": "L3",
          "ticker": "AAA",
          "shares": "3",
          "price": "10",
          "cost_basis_per_share": "5",
          "holding_period": "long_term",
          "asset_class": "equity"
        },
        {
          "lot_id": "S1",
          "ticker": "AAA",
          "shares": "2",
          "price": "10",
          "cost_basis_per_share": "9",
          "holding_period": "short_term",
          "asset_class": "equity"
        },
        {
          "lot_id": "CASH",
          "ticker": "USD",
          "shares": "80",
          "price": "1",
          "cost_basis_per_share": "1",
          "holding_period": "not_applicable",
          "asset_class": "cash"
        }
      ]
    }
  ],
  "max_non_cash_weight": "0.25"
};
