# VoiceOps

A small language model, fine-tuned to decide when a customer support agent should **act**, **ask a question** or **say no**.

**On 189 store chats it had never seen, the fine-tuned 1.5B model chose the right action 95.8% of the time. A 7B model with careful instructions and three examples reached 59.3%.**

## The problem

An AI agent can use tools such as `start_return`. Small models often use a tool even when they should not, and make up the missing details.

Example: "Order a masala dosa for me". The untrained model did not ask which restaurant or which address. It invented a restaurant called "My Favourite Dosa House" and sent the food to "Home".

The model must choose one action:

| Action | When |
|---|---|
| `call` | A tool fits and the customer gave every required detail |
| `ask` | A tool fits but a detail is missing |
| `refuse` | No tool can do what the customer wants |

## Final test

These questions were locked away during the whole project. The final model was chosen first, and nothing was trained or changed after seeing these scores. The ranges in brackets are 95% ranges.

**Store chats (189)**

| | Untrained 1.5B | 7B, same instructions | 7B, careful instructions + 3 examples | Fine-tuned 1.5B |
|---|---|---|---|---|
| Right action | 23.8% (18 to 30) | 26.5% (21 to 33) | 59.3% (52 to 66) | **95.8% (93 to 98)** |
| Wrong calls (lower is better) | 43.7% | 32.5% | 39.7% | **1.6% (0 to 4)** |
| Correct calls (higher is better) | 55.6% | 58.7% | **98.4%** | 96.8% |
| Tool and every detail exactly right | 49.2% | 52.4% | 88.9% | **92.1%** |
| Replies that broke the format | 82 | 85 | 1 | 0 |

**General questions with many kinds of tools (1,500)**

| | Untrained 1.5B | 7B, same instructions | 7B, careful instructions + 3 examples | Fine-tuned 1.5B |
|---|---|---|---|---|
| Right action | 37.9% (36 to 39) | 49.1% (47 to 51) | 55.7% (54 to 57) | **64.5% (62 to 67)** |
| Wrong calls (lower is better) | 75.3% | 54.9% | 59.4% | **16.1%** |
| Correct calls (higher is better) | 87.0% | 87.2% | **96.6%** | 64.8% |
| Replies that broke the format | 143 | 131 | 22 | 0 |

How to read this fairly:

- The careful 7B ran out of GPU memory on the 12 longest general questions. They were answered afterwards, one at a time, with the same model and prompt.
- The careful 7B is the fair rival. With the same instructions as ours, both untrained models often answered store customers in plain text, which counts as wrong here.
- The store chats use the same 8 tools and the same kind of data as the training set. That is the job this model is made for, but it is also a home advantage.
- On general questions, the fine-tuned model misses about 1 in 3 cases where it should use a tool. The other models use tools more, but often when they shouldn't.

## Serving on a GPU

The full 16-bit model on **one free T4 GPU**, served with [vLLM](https://github.com/vllm-project/vllm). Every simulated customer sends a store chat with all 8 tools, waits for the reply and sends the next one. No chat is sent twice.

| Customers at once | Chats per second | Median wait | 95 of 100 wait less than | Chats per second without the prefix cache |
|---|---|---|---|---|
| 1, plain `transformers` | 0.59 | 1.6 s | 2.4 s | - |
| 1 | 1.26 | 0.8 s | 1.1 s | 0.94 |
| 4 | 3.73 | 0.9 s | 1.7 s | 1.89 |
| 16 | 6.56 | 2.3 s | 3.5 s | 2.43 |
| 32 | 7.52 | 3.7 s | 6.3 s | 2.56 |
| 64 | 8.74 | 6.4 s | 11.7 s | 2.67 |
| 128 | **9.18** | 12.2 s | 22.2 s | 2.68 |

- **15 times more chats** than answering one at a time (9.18 against 0.59 per second), and none of the 2,360 requests failed.
- **The prefix cache gives 3.4 times more** at 128 customers. Every chat starts with the same rules and tools, so vLLM reads that part once.
- **After about 16 customers, more of them mostly means longer waits.** Going from 16 to 128 brings 40% more chats per second, but the median wait grows from 2.3 to 12.2 seconds. So about 16 chats at once is a sensible limit for this GPU.
- The model stayed the same: 96.7% on the 150 practice store chats, as before.

The test program ran on the same machine as the model, so internet delay is not included. Replies are short. Another GPU or longer replies would change these numbers.

## Practice results

Practice sets, never used for training. They were used to choose the final model.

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
- [x] Final test on the locked questions, with a larger model for comparison
- [x] Request limits (Redis)
- [x] Waiting line and monitoring
- [x] Serve the model on a GPU, make it smaller, and load test it
- [x] Background jobs that pay the refunds
- [x] Simple chat page
- [x] Voice: speak, check the text, hear the answer

## Data and licences

- [When2Call](https://huggingface.co/datasets/nvidia/When2Call) by NVIDIA (Ross et al., NAACL 2025), CC BY 4.0, filtered and reformatted
- [ABCD](https://github.com/asappresearch/abcd) by ASAPP (Chen et al., NAACL 2021), MIT, turned into labelled examples
