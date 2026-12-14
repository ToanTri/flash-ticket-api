from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
import joblib
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import accuracy_score, classification_report, f1_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
KB_DIR = DATA_DIR / "knowledge_base"
MODEL_DIR = BASE_DIR / "models_store"
INTENTS_FILE = DATA_DIR / "training_intents.json"
ACTIVE_LEARNING_FILE = DATA_DIR / "active_learning_samples.json"
MODEL_PATH = MODEL_DIR / "ticket_bot_model.joblib"
METRICS_PATH = MODEL_DIR / "training_metrics.json"


def load_training_samples() -> tuple[list[str], list[str], dict[str, int]]:
    raw = json.loads(INTENTS_FILE.read_text(encoding="utf-8-sig"))
    texts: list[str] = []
    labels: list[str] = []
    per_intent: dict[str, int] = {}

    for item in raw.get("intents", []):
        tag = item["tag"]
        examples = item.get("examples", [])
        per_intent[tag] = per_intent.get(tag, 0) + len(examples)
        for ex in examples:
            texts.append(ex.strip())
            labels.append(tag)

    if ACTIVE_LEARNING_FILE.exists():
        extra = json.loads(ACTIVE_LEARNING_FILE.read_text(encoding="utf-8-sig"))
        for item in extra:
            tag = item["intent"]
            text = item["text"].strip()
            if text and tag in per_intent:
                texts.append(text)
                labels.append(tag)
                per_intent[tag] += 1

    return texts, labels, per_intent


def build_knowledge_chunks() -> list[dict[str, str]]:
    chunks: list[dict[str, str]] = []
    if not KB_DIR.exists():
        return chunks

    for md_file in sorted(KB_DIR.glob("*.md")):
        content = md_file.read_text(encoding="utf-8-sig")
        sections = [s.strip() for s in content.split("## ") if s.strip()]
        for sec in sections:
            lines = sec.splitlines()
            title = lines[0].strip()
            body = "\n".join(lines[1:]).strip()
            chunks.append(
                {
                    "source": md_file.name,
                    "title": title,
                    "content": f"{title}\n{body}".strip(),
                }
            )
    return chunks


def train_and_save_model() -> dict:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    texts, labels, per_intent = load_training_samples()

    classifier = Pipeline(
        [
            ("tfidf", TfidfVectorizer(ngram_range=(1, 2), lowercase=True, sublinear_tf=True)),
            (
                "clf",
                CalibratedClassifierCV(
                    LinearSVC(C=1.0, class_weight="balanced", random_state=42),
                    cv=3,
                ),
            ),
        ]
    )

    cv = StratifiedKFold(n_splits=3, shuffle=True, random_state=42)
    oof_preds = cross_val_predict(classifier, texts, labels, cv=cv)
    acc = round(float(accuracy_score(labels, oof_preds)), 4)
    macro_f1 = round(float(f1_score(labels, oof_preds, average="macro")), 4)
    cls_report = classification_report(labels, oof_preds, output_dict=True, zero_division=0)

    classifier.fit(texts, labels)

    chunks = build_knowledge_chunks()
    rag_vectorizer = TfidfVectorizer(ngram_range=(1, 2), lowercase=True, sublinear_tf=True)
    rag_matrix = rag_vectorizer.fit_transform([c["content"] for c in chunks]) if chunks else None

    bundle = {
        "intent_pipeline": classifier,
        "rag_vectorizer": rag_vectorizer,
        "rag_matrix": rag_matrix,
        "rag_chunks": chunks,
        "trained_at": datetime.now(timezone.utc).isoformat(),
    }
    joblib.dump(bundle, MODEL_PATH)

    metrics = {
        "model_type": "TF-IDF (1-2 ngram) + Calibrated LinearSVC + Local RAG",
        "total_samples": len(texts),
        "intents_count": len(per_intent),
        "samples_per_intent": per_intent,
        "knowledge_chunks_count": len(chunks),
        "cv_accuracy": acc,
        "cv_macro_f1": macro_f1,
        "per_class_f1": {
            tag: round(float(cls_report[tag]["f1-score"]), 4)
            for tag in per_intent
            if tag in cls_report
        },
        "trained_at": bundle["trained_at"],
    }
    METRICS_PATH.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    return metrics


if __name__ == "__main__":
    result = train_and_save_model()
    print("=== KET QUA HUAN LUYEN MO HINH AI NOI BO (FLASH-TICKET BOT) ===")
    print(f"- Mo hinh: {result['model_type']}")
    print(f"- Tong mau huan luyen: {result['total_samples']} ({result['intents_count']} intents)")
    print(f"- So doan tri thuc RAG: {result['knowledge_chunks_count']} chunks")
    print(f"- Do chinh xac Cross-Validation (Accuracy): {result['cv_accuracy'] * 100:.2f}%")
    print(f"- Diem F1 trung binh (Macro F1-Score): {result['cv_macro_f1'] * 100:.2f}%")
    print(f"- Da luu model tai: {MODEL_PATH}")
