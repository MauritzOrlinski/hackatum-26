import json

import numpy as np

from waterpoint.ml.prototype import INDICATORS, load_panel, split_panel


def test_no_future_features_or_interpolated_targets(tmp_path):
    for key in INDICATORS:
        (tmp_path / f"{key}.json").write_text(
            json.dumps(
                {
                    "countries": {
                        "AAA": [
                            {"year": 2000, "value": 10},
                            {"year": 2002, "value": 90},
                            {"year": 2009, "value": 95},
                        ]
                    }
                }
            )
        )
    panel, _ = load_panel(tmp_path)
    rows = panel.set_index("year")
    assert rows.loc[2001, "literacy"] == 10
    assert rows.loc[2001, "literacy_age"] == 1
    assert np.isnan(rows.loc[2000, "literacy_next"])
    assert np.isnan(rows.loc[2001, "literacy_next"])
    assert np.isnan(rows.loc[2008, "literacy"])


def test_geographic_and_temporal_holdout():
    panel, _ = load_panel()
    train, test, held = split_panel(panel, "basic_sanitation")
    assert len(train) > 100 and len(test) > 10
    assert set(train.country).isdisjoint(test.country)
    assert (train.year + 1 <= 2020).all()
    assert (test.year + 1 > 2020).all()
    assert set(test.country) <= set(held)
