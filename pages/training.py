"""Model training dashboard."""
import sys
sys.path.insert(0, ".")

import streamlit as st

from stock_monitor.ml.registry import MODEL_REGISTRY

st.set_page_config(page_title="Training", page_icon="🤖", layout="wide")
st.title("Model Training")

st.subheader("Available Models")
for name, cfg in MODEL_REGISTRY.items():
    with st.expander(f"{name.upper()} — {cfg['description']}"):
        st.json(cfg["params"])

st.subheader("Train a Model")

col1, col2 = st.columns(2)
with col1:
    model = st.selectbox("Model", list(MODEL_REGISTRY.keys()), index=1)
    label = st.selectbox("Label", ["LABEL_R1", "LABEL_R5", "LABEL_R21"], index=1)
with col2:
    start_date = st.date_input("Start date", value=None)
    top_k = st.number_input("Top K", min_value=10, max_value=200, value=50, step=10)

if st.button("Start Training", type="primary"):
    with st.spinner("Training in progress..."):
        from stock_monitor.ml.trainer import run_walkforward

        label_config = (
            [f"Ref($close, -{int(label.split('R')[1])})/$close - 1"],
            [label],
        )

        result = run_walkforward(
            model_name=model,
            label=label_config,
            start_date=str(start_date) if start_date else "2022-01-01",
            top_k=top_k,
        )

        st.success(f"Training complete. {len(result['predictions'])} windows.")
        st.session_state["last_train_result"] = result

if "last_train_result" in st.session_state:
    result = st.session_state["last_train_result"]
    st.subheader("Last Training Result")
    st.write(f"Trained models: {len(result['models'])}")
    st.write(f"Prediction windows: {len(result['predictions'])}")
    if result["predictions"]:
        st.write("Sample predictions:")
        st.dataframe(result["predictions"][0].head(10))
