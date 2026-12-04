"""Training script for the transformer topic classifier."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from sklearn.model_selection import train_test_split

from core.domovoy.nlp.transformer_classify import (
    TransformerTopicClassifier,
    TransformerClassifierConfig,
    create_default_classifier,
)
from core.domovoy.topics import TOPICS
from core.domovoy import config


def load_training_data(data_dir: Path) -> tuple[list[str], list[int]]:
    """Load training data from the pipeline output."""
    train_file = data_dir / "stage1.pkl"
    if train_file.exists():
        import pickle
        with open(train_file, "rb") as f:
            data = pickle.load(f)

        appeals = data[1]

        texts = []
        labels = []

        if "topic" in appeals.columns:
            for _, row in appeals.iterrows():
                if row.get("topic") and row["topic"] in config.TOPIC_SEVERITY:
                    text = row.get("clean_text", row.get("lemma_text", ""))
                    if text and str(text).strip():
                        texts.append(str(text).strip())
                        labels.append(config.TOPIC_SEVERITY.get(row["topic"], 0))

        return texts, labels

    appeals_file = data_dir / "input" / "resolved.csv"
    if appeals_file.exists():
        df = pd.read_csv(appeals_file)
        texts = df["description"].fillna("").tolist()
        labels = []
        for _, row in df.iterrows():
            hint = row.get("topic_hint", "")
            hint_lower = str(hint).lower().strip()
            found = False
            for i, cls in enumerate(TOPICS):
                if hint_lower == cls.lower() or hint_lower in cls.lower():
                    labels.append(i)
                    found = True
                    break
            if not found:
                labels.append(len(TOPICS))

        return texts, labels

    appeals_file = data_dir.parent / "datasets" / "hackathon-zhkh-v14" / "appeals.parquet"
    if appeals_file.exists():
        import pyarrow.parquet as pq
        df = pq.read_table(str(appeals_file)).to_pandas()

        df = df.sample(n=min(5000, len(df)), random_state=42)

        texts = df["description"].fillna("").tolist()
        labels = []
        for _, row in df.iterrows():
            hint = str(row.get("subsubject", "")).lower()
            found = False
            for i, cls in enumerate(TOPICS):
                if hint in cls.lower():
                    labels.append(i)
                    found = True
                    break
            if not found:
                labels.append(len(TOPICS))

        return texts, labels

    return [], []


def prepare_dataset(texts: list[str], labels: list[int], test_size: float = 0.2) -> dict:
    """Prepare train/validation split."""
    valid_mask = np.array(labels) < len(TOPICS)

    valid_texts = [t for t, v in zip(texts, valid_mask) if v]
    valid_labels = [l for l, v in zip(labels, valid_mask) if v]

    if len(valid_texts) < 100:
        print(f"Warning: Only {len(valid_texts)} valid training samples after filtering")

    X_train, X_val, y_train, y_val = train_test_split(
        valid_texts, valid_labels,
        test_size=test_size,
        random_state=42,
        stratify=valid_labels if len(set(valid_labels)) > 1 else None,
    )

    return {
        "train_texts": X_train,
        "train_labels": y_train,
        "val_texts": X_val,
        "val_labels": y_val,
        "class_names": list(TOPICS),
    }


def train_model(
    train_texts: list[str],
    train_labels: list[int],
    val_texts: list[str],
    val_labels: list[int],
    class_names: list[str],
    epochs: int = 3,
    batch_size: int = 32,
    learning_rate: float = 2e-5,
) -> TransformerTopicClassifier:
    """Train the transformer classifier."""

    clf = create_default_classifier(class_names)
    clf.config.epochs = epochs
    clf.config.batch_size = batch_size
    clf.config.learning_rate = learning_rate

    history = clf.fit(
        train_texts,
        train_labels,
        val_texts=val_texts,
        val_labels=val_labels,
        epochs=epochs,
        batch_size=batch_size,
        use_replay=True,
    )

    return clf, history


def evaluate_model(clf: TransformerTopicClassifier, val_texts: list[str], val_labels: list[int], batch_size: int = 32) -> dict:
    """Evaluate model performance."""
    metrics = clf._evaluate(val_texts, val_labels, batch_size)
    return metrics


def main():
    parser = argparse.ArgumentParser(description="Train transformer topic classifier")
    parser.add_argument("--data", default="data/real", help="Path to pipeline data directory")
    parser.add_argument("--epochs", type=int, default=3, help="Number of training epochs")
    parser.add_argument("--batch-size", type=int, default=32, help="Batch size")
    parser.add_argument("--lr", type=float, default=2e-5, help="Learning rate")
    parser.add_argument("--samples", type=int, default=5000, help="Max samples to use for training")
    parser.add_argument("--output", default="models/transformer", help="Output directory for trained model")

    args = parser.parse_args()

    data_dir = Path(args.data)

    print(f"Loading training data from {data_dir}...")
    texts, labels = load_training_data(data_dir)
    print(f"Loaded {len(texts)} texts, {len(labels)} labels")

    if len(texts) == 0:
        print("No training data found. Loading from raw dataset...")
        appeals_file = Path("datasets/hackathon-zhkh-v14/appeals.parquet")
        if appeals_file.exists():
            import pyarrow.parquet as pq
            df = pq.read_table(str(appeals_file)).to_pandas()
            df = df.sample(n=min(args.samples, len(df)), random_state=42)
            texts = df["description"].fillna("").tolist()
            labels = []
            for _, row in df.iterrows():
                hint = str(row.get("subsubject", "")).lower()
                found = False
                for i, cls in enumerate(TOPICS):
                    if hint in cls.lower():
                        labels.append(i)
                        found = True
                        break
                if not found:
                    labels.append(len(TOPICS))
        else:
            print("Could not load dataset either.")
            return

    print("Preparing dataset...")
    dataset = prepare_dataset(texts, labels)

    print(f"Train: {len(dataset['train_texts'])} samples")
    print(f"Val: {len(dataset['val_texts'])} samples")
    print(f"Classes: {dataset['class_names']}")

    print(f"\nTraining transformer classifier for {args.epochs} epochs...")
    clf, history = train_model(
        train_texts=dataset["train_texts"],
        train_labels=dataset["train_labels"],
        val_texts=dataset["val_texts"],
        val_labels=dataset["val_labels"],
        class_names=dataset["class_names"],
        epochs=args.epochs,
        batch_size=args.batch_size,
        learning_rate=args.lr,
    )

    print("\nEvaluating on validation set...")
    metrics = evaluate_model(clf, dataset["val_texts"], dataset["val_labels"])
    print(f"Validation loss: {metrics['loss']:.4f}")
    print(f"Validation accuracy: {metrics['acc']:.4f}")

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    clf.save(output_dir)
    print(f"\nModel saved to {output_dir}")

    with open(output_dir / "training_history.json", "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)

    print("\nSample predictions:")
    clf.head.eval()
    with torch.no_grad():
        for i in range(min(5, len(dataset["val_texts"]))):
            probs = clf.predict_proba([dataset["val_texts"][i]])
            pred_idx = probs.argmax(axis=1)[0]
            pred_label = clf.idx_to_class[pred_idx]
            true_label = dataset["val_labels"][i]
            print(f"  Text: {dataset['val_texts'][i][:80]}...")
            print(f"  Predicted: {pred_label}, Actual: {clf.idx_to_class[true_label]}")
            print(f"  Probabilities: {probs[0].round(3)}")
            print()

    print("Training complete!")


if __name__ == "__main__":
    main()