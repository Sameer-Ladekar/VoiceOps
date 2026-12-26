# VoiceOps

A small language model, fine-tuned to decide when a customer support agent should **act**, **ask a question** or **say no**.

**Status: in progress.** The first model is being trained. The after-training scores will be added here once they are measured.

## The problem

An AI agent can use tools such as `start_return`. Small models often use a tool even when they should not, and make up the missing details.

Example: "Order a masala dosa for me". The untrained model did not ask which restaurant or which address. It invented a restaurant called "My Favourite Dosa House" and sent the food to "Home".

The model must choose one action:

| Action | When |
|---|---|
| `call` | A tool fits and the customer gave every required detail |
| `ask` | A tool fits but a detail is missing |
| `refuse` | No tool can do what the customer wants |

## Results so far

Practice sets, never used for training:

| | General (600 questions) | | Store chats (150) | |
|---|---|---|---|---|
| | Untrained model | Word-count classifier | Untrained model | Word-count classifier |
| Right action | 38.5% | 45.2% | 31.3% | 65.3% |
| Wrong calls (lower is better) | 78.8% | 25.8% | 55.0% | 12.0% |
| Correct calls (higher is better) | 90.0% | 33.5% | 76.0% | 72.0% |

- **Wrong calls:** how often it used a tool when it should have asked or refused.
- **Correct calls:** how often it used a tool when it should have. Both are tracked, so a model cannot win by refusing everything.
- The classifier only picks the action. It cannot choose the tool or fill in the details.

A separate test set stays locked until the end.

## How it works

1. `data/prepare_support_data.py` turns real store chats into call, ask and refuse examples by rules.
2. `data/prepare_training_data.py` cleans the When2Call examples and joins both into `train.jsonl` (3,900 examples, 1,300 per action).
3. `notebooks/01_before_score.ipynb` scores the untrained model.
4. `notebooks/02_fine_tune.ipynb` trains it with LoRA and scores it again.
5. `notebooks/03_simpler_options.ipynb` compares it with a word-count classifier and a careful prompt.

The model is `Qwen/Qwen2.5-1.5B-Instruct`. The notebooks run on Kaggle's free GPU (T4).

To create the data (Python 3, no extra packages):

```
cd data
python prepare_support_data.py
python prepare_training_data.py
```

## Next

- [ ] After-training scores
- [ ] Final test on the locked questions, with a larger model for comparison
- [ ] Store backend (FastAPI, Postgres, Redis)
- [ ] Serve the model on a GPU, make it smaller, and load test it
- [ ] Voice

## Data and licences

- [When2Call](https://huggingface.co/datasets/nvidia/When2Call) by NVIDIA (Ross et al., NAACL 2025), CC BY 4.0, filtered and reformatted
- [ABCD](https://github.com/asappresearch/abcd) by ASAPP (Chen et al., NAACL 2021), MIT, turned into labelled examples
