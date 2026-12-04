import sys
sys.path.insert(0, '/Users/anisim/Desktop/umnoe-zhkh-main 2 — копия')

from core.domovoy.nlp import create_default_classifier
from core.domovoy.topics import TOPICS

# Create classifier
clf = create_default_classifier(list(TOPICS))
print(f"Created classifier with {clf.num_classes} classes")
print(f"Classes: {clf.classes}")

# Test encoding
test_texts = [
    "Протекает крыша в квартире 5, подъезд 2",
    "Нет горячей воды уже неделю",
    "Спасибо за уборку во дворе",
]
embeddings = clf.encode_texts(test_texts)
print(f"Embeddings shape: {embeddings.shape}")

# Test prediction
probs = clf.predict_proba(test_texts)
print(f"Probs shape: {probs.shape}")
print(f"Predictions: {clf.predict(test_texts)}")

print("\nBasic test passed!")