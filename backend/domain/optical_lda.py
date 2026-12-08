from sklearn.discriminant_analysis import LinearDiscriminantAnalysis
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def features(rows):
    return [[r["thickness_um"], r["transmission_pct"]] for r in rows]


def predict(calibration, scans):
    model = make_pipeline(StandardScaler(), LinearDiscriminantAnalysis(solver="lsqr", shrinkage="auto"))
    model.fit(features(calibration), [r["sheet_count"] for r in calibration])
    double_column = list(model.classes_).index(2)
    scores = model.predict_proba(features(scans))[:, double_column]
    return [float(p) for p in scores]
