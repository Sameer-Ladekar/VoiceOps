# VoiceOps

A small language model, fine-tuned to decide when a customer support agent should **act**, **ask a question** or **say no**.

**Status: in progress.** The model is trained and scored on the practice sets, and the store backend works. The final test on locked questions comes next.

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

Practice sets, never used for training.

**Store chats (150)**

| | Untrained | Careful prompt | Word-count classifier | Fine-tuned |
|---|---|---|---|---|
| Right action | 31.3% | 45.3% | 65.3% | **96.7%** |
| Wrong calls (lower is better) | 55.0% | 74.0% | 12.0% | **1.0%** |
| Correct calls (higher is better) | 76.0% | **98.0%** | 72.0% | 94.0% |
| Tool and every detail exactly right | 68.0% | 84.0% | - | **90.0%** |

**General questions with many kinds of tools (600)**

| | Untrained | Careful prompt | Word-count classifier | Fine-tuned |
|---|---|---|---|---|
| Right action | 38.5% | 43.8% | 45.2% | **65.2%** |
| Wrong calls (lower is better) | 78.8% | 68.2% | 25.8% | **14.0%** |
| Correct calls (higher is better) | **90.0%** | 87.0% | 33.5% | 58.5% |

- **Wrong calls:** how often it used a tool when it should have asked or refused.
- **Correct calls:** how often it used a tool when it should have. Both are tracked, so a model cannot win by refusing everything.
- The careful prompt is the untrained model with clearer rules and three worked examples.
- The classifier only picks the action. It cannot choose the tool or fill in the details.

### Two training rounds

The first model was too careful on general questions, so the second round used more examples where a tool is right and a value must be converted.

| | First training (3,900 examples) | Second training (4,700 examples) |
|---|---|---|
| General: right action | 65.0% | 65.2% |
| General: correct calls | 46.5% | **58.5%** |
| General: wrong calls | **8.2%** | 14.0% |
| Store chats: right action | 95.3% | 96.7% |

This is a trade, not a pure gain: it uses tools more often when it should, and a little more often when it should not. The second model is used from here on.

### What is still weak

- On general questions it still misses about 4 in 10 cases where it should use a tool.
- The store chats use the same 8 tools as the training data, so that set is the easier one.
- Training examples offered 1 to 4 tools, but the real store offers all 8. With all 8 offered (100 store chats where the answer is call or ask), it picks the right action in 92%, makes 4% wrong calls, and gets the tool and every detail exactly right in 80%.
- It sometimes calls a tool with an empty detail, such as `"email": null`. The backend blocks this.
- When one request is finished and the customer starts another in the same chat, it can ask for the wrong details. The training chats stop at the first decision, so it never saw this.

### The small version

`notebooks/05_make_small.ipynb` stores each number of the final model in about 4 bits, so it runs on a laptop. Both versions answered the same 150 practice store chats:

| | 16-bit | 4-bit |
|---|---|---|
| File size | 3.09 GB | 0.99 GB |
| Accuracy | 96.7% | 92.7% |
| Wrong calls (lower is better) | 1.0% | 1.0% |
| Correct calls | 94.0% | 90.0% |
| Tool and every detail exactly right | 90.0% | 84.0% |
| Seconds per reply on Kaggle's CPU | 15.9 | 10.6 |

A separate test set stays locked until the end.

## Architecture

```mermaid
flowchart TD
    customer([Customer]) -->|types or speaks| page[Chat page]
    page -->|recording| whisper[Whisper writes it down]
    whisper -->|text to check before sending| page
    page -->|message + login token| api[FastAPI]
    api -->|count messages| redis[(Redis: request limits)]
    api --> line[Waiting line: 4 chats at once, 16 waiting]
    line --> model[Fine-tuned 1.5B model]
    model -->|ask or refuse| reply[Reply to the customer]
    model -->|call| checks{Did the customer give every detail?}
    checks -->|no| reply
    checks -->|yes| rules[Store rules in Python]
    rules --> db[(Postgres: orders, refunds, jobs, cases, chat log)]
    worker[Worker: pays the refunds in the background] --> db
    rules --> reply
```

The model only suggests an action. Plain code checks it, and the logged-in customer's id comes from the login token, so the model can never touch another customer's order.

## How it works

1. `data/prepare_support_data.py` turns real store chats into call, ask and refuse examples by rules.
2. `data/prepare_training_data.py` cleans the When2Call examples and joins both into `train.jsonl` (3,900 examples, 1,300 per action).
3. `notebooks/01_before_score.ipynb` scores the untrained model.
4. `notebooks/02_fine_tune.ipynb` trains it with LoRA and scores it again.
5. `notebooks/03_simpler_options.ipynb` compares it with a word-count classifier and a careful prompt.
6. `notebooks/04_fix_weak_spot.ipynb` builds the second training set (also in `data/prepare_training_data_v2.py`) and trains the final model.
7. `notebooks/05_make_small.ipynb` shrinks the final model from 3.09 GB to 0.99 GB, so it can run on a normal laptop.
8. `notebooks/06_final_test.ipynb` scores the final model once on locked questions, next to a model almost 5 times bigger.
9. `notebooks/07_serve_and_load_test.ipynb` serves the model with vLLM on a GPU and measures how many customers it can handle at once.
10. `backend/` is the practice store that the model acts on. It checks every call before anything changes. See [its README](backend/README.md).

The model is `Qwen/Qwen2.5-1.5B-Instruct`. The notebooks run on Kaggle's free GPU (T4).

To create the data (Python 3, no extra packages):

```
cd data
python prepare_support_data.py
python prepare_training_data.py
python prepare_training_data_v2.py
```

## Next

- [x] Fine-tune, and compare with simpler options
- [x] Store backend with login (FastAPI, Postgres)
- [ ] Final test on the locked questions, with a larger model for comparison
- [x] Request limits (Redis)
- [x] Waiting line and monitoring
- [ ] Serve the model on a GPU, make it smaller, and load test it
- [x] Background jobs that pay the refunds
- [x] Simple chat page
- [x] Voice: speak, check the text, hear the answer

## Data and licences

- [When2Call](https://huggingface.co/datasets/nvidia/When2Call) by NVIDIA (Ross et al., NAACL 2025), CC BY 4.0, filtered and reformatted
- [ABCD](https://github.com/asappresearch/abcd) by ASAPP (Chen et al., NAACL 2021), MIT, turned into labelled examples
