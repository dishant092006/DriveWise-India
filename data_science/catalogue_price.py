"""Estimate snapshot ex-showroom prices using only public catalogue data."""
import csv
from functools import lru_cache
from math import exp, log
import re
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import make_pipeline
from database.seed import PUBLIC_CATALOGUE


@lru_cache(maxsize=1)
def catalogue():
    with PUBLIC_CATALOGUE.open(encoding="utf-8-sig", newline="") as file:
        return {(r["brand"], r["model"], r["variant"]): r for r in csv.DictReader(file)}


def features(brand, model, variant, fuel, gearbox, seats):
    values = {"brand": brand.casefold(), "model": (brand+" "+model).casefold(),
              "fuel": fuel.casefold(), "gearbox": gearbox.casefold(), "seats": str(seats or "unknown")}
    for word in re.findall(r"[a-z0-9]+", variant.casefold()):
        values["trim_"+word] = 1
    return values


@lru_cache(maxsize=1)
def trained():
    rows = list(catalogue().values())
    x = [features(r["brand"],r["model"],r["variant"],r["fuel_type"],r["transmission_type"],r["seats"]) for r in rows]
    prices = [float(r["price_inr"]) for r in rows]
    y = [log(v) for v in prices]
    train, test = next(GroupShuffleSplit(n_splits=1,test_size=.2,random_state=42).split(x,groups=[r["modelId"] for r in rows]))
    model = make_pipeline(DictVectorizer(), Ridge(alpha=1.0,solver="lsqr"))
    model.fit([x[i] for i in train],[y[i] for i in train])
    predicted = [exp(v) for v in model.predict([x[i] for i in test])]
    score = round(mean_absolute_error([prices[i] for i in test],predicted))
    model.fit(x,y)
    return model, {"training_variants":len(rows),"held_out_variants":len(test),"unseen_model_mae_inr":score}


def estimate(brand,model,variant,fuel,gearbox,seats):
    estimator,_ = trained()
    return round(exp(estimator.predict([features(brand,model,variant,fuel,gearbox,seats)])[0]))
