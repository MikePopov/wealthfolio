//! Regression coverage for cash filtering and model-visible truncation metadata.

#![cfg(feature = "test-utils")]
#![allow(clippy::unwrap_used, clippy::panic, reason = "test code")]

use std::sync::Arc;

use chrono::NaiveDate;
use rust_decimal::Decimal;
use serde_json::{json, Value};
use wealthfolio_agent_tools::{constants::MAX_HOLDINGS, AgentTool};
use wealthfolio_ai::env::test_env::{MockAccountService, MockEnvironment, MockHoldingsService};
use wealthfolio_ai::tools::{GetHoldings, RigAgentTool};
use wealthfolio_core::accounts::Account;
use wealthfolio_core::holdings::{Holding, HoldingType, Instrument, MonetaryValue};

fn holding(index: usize, holding_type: HoldingType) -> Holding {
    Holding {
        id: format!("holding-{index}"),
        account_id: "account-1".to_string(),
        holding_type,
        is_closed: false,
        instrument: Some(Instrument {
            id: format!("asset-{index}"),
            symbol: format!("ASSET{index}"),
            name: None,
            currency: "USD".to_string(),
            notes: None,
            pricing_mode: "MARKET".to_string(),
            preferred_provider: None,
            exchange_mic: None,
            instrument_type: None,
            classifications: None,
        }),
        asset_kind: None,
        quantity: Decimal::ONE,
        open_date: None,
        lots: None,
        contract_multiplier: Decimal::ONE,
        local_currency: "USD".to_string(),
        base_currency: "USD".to_string(),
        translate_observed_basis: false,
        fx_rate: None,
        market_value: MonetaryValue::new(Decimal::from(100), Decimal::from(100)),
        cost_basis: None,
        price: None,
        purchase_price: None,
        unrealized_gain: None,
        unrealized_gain_pct: None,
        realized_gain: None,
        realized_gain_pct: None,
        total_gain: None,
        total_gain_pct: None,
        income: None,
        total_return: None,
        total_return_pct: None,
        return_basis: None,
        day_change: None,
        day_change_pct: None,
        prev_close_value: None,
        weight: Some(Decimal::ZERO),
        as_of_date: NaiveDate::from_ymd_opt(2026, 1, 1).unwrap(),
        metadata: None,
        source_account_ids: Vec::new(),
    }
}

async fn check_counts(non_cash: usize, cash: usize, alternative: bool) {
    let mut rows = Vec::new();
    // Interleave cash to also check filtering occurs before the output limit.
    for index in 0..non_cash.max(cash) {
        if index < cash {
            rows.push(holding(index, HoldingType::Cash));
        }
        if index < non_cash {
            let kind = if alternative && index == 0 {
                HoldingType::AlternativeAsset
            } else {
                HoldingType::Security
            };
            rows.push(holding(index, kind));
        }
    }
    for args in [
        json!({}),
        json!({"accountId": "account-1", "viewMode": "table"}),
    ] {
        let mut env = MockEnvironment::new();
        env.account_service = Arc::new(MockAccountService {
            accounts: vec![Account {
                id: "account-1".to_string(),
                name: "Synthetic account".to_string(),
                account_type: "SECURITIES".to_string(),
                currency: "USD".to_string(),
                is_active: true,
                ..Account::default()
            }],
        });
        env.holdings_service = Arc::new(MockHoldingsService {
            holdings: rows.clone(),
            ..MockHoldingsService::default()
        });
        let env = Arc::new(env);
        let direct = GetHoldings
            .call(env.clone(), args.clone())
            .await
            .unwrap()
            .content;
        let adapted = RigAgentTool::new(Arc::new(GetHoldings), env)
            .call(args.clone())
            .await
            .unwrap();
        assert_eq!(
            direct, adapted,
            "the model must receive the same catalog JSON"
        );
        let returned = non_cash.min(MAX_HOLDINGS);
        let holdings = direct["holdings"].as_array().unwrap();
        assert_eq!(holdings.len(), returned);
        assert!(holdings.iter().all(|row| row["holdingType"] != "Cash"));
        for (index, row) in holdings.iter().enumerate() {
            assert_eq!(row["symbol"], json!(format!("ASSET{index}")));
            assert_eq!(row["quantity"], json!(1.0));
        }
        assert_eq!(direct["totalValue"], json!(returned as f64 * 100.0));
        assert_eq!(
            direct["accountScope"],
            args.get("accountId").cloned().unwrap_or(json!("all"))
        );
        assert_eq!(
            direct["viewMode"],
            args.get("viewMode").cloned().unwrap_or(json!("treemap"))
        );
        if non_cash > MAX_HOLDINGS {
            assert_eq!(direct["originalCount"], json!(non_cash));
            assert_eq!(direct["truncated"], Value::Bool(true));
        } else {
            assert!(direct.get("originalCount").is_none());
            assert!(direct.get("truncated").is_none());
        }
    }
}

#[tokio::test]
async fn holdings_count_excludes_cash_without_claiming_truncation() {
    check_counts(4, 2, false).await;
}

#[tokio::test]
async fn holdings_count_at_limit_is_not_truncated_by_cash() {
    check_counts(MAX_HOLDINGS, 2, false).await;
}

#[tokio::test]
async fn holdings_count_over_limit_counts_only_non_cash() {
    check_counts(MAX_HOLDINGS + 1, 2, false).await;
}

#[tokio::test]
async fn holdings_count_handles_empty_and_cash_only_portfolios() {
    check_counts(0, 0, false).await;
    check_counts(0, 2, false).await;
}

#[tokio::test]
async fn holdings_count_keeps_alternative_assets_and_no_cash_behavior() {
    check_counts(4, 2, true).await;
    check_counts(MAX_HOLDINGS + 1, 0, false).await;
}
