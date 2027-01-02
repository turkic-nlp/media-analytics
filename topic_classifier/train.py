"""Fine-tune mmBERT on the topics. Made for one Apple GPU; also runs on NVIDIA.

    python train.py --bench         # how long an epoch takes here, trains nothing
    python train.py                 # mmBERT base, all scripts mixed

Stop with Ctrl-C and start again with the same command: training goes on where it stopped (a checkpoint is also written every
--save-minutes). After every epoch the model is scored on dev; the best epoch is kept and scored on test once at the end.
Results: data/results/<name>.json (./train.sh results), model: data/models/<name>/ (loads with transformers as usual).

Memory: word pieces that no text of ours uses are left out during training. They would not change anyway; the saved model has
the complete table again, so it also reads new texts.
"""
import argparse
import math
import os
import random
import signal
import sys
import time

import numpy as np
import torch
import transformers
from transformers import AutoModelForSequenceClassification, AutoTokenizer, get_linear_schedule_with_warmup

import data
import results
from data import DATA, IDS

LR = {"mmbert": 3e-5, "xlm-roberta": 2e-5}
SPECIAL = 16                    # the first word pieces hold padding, mask etc.; they keep their numbers


class Texts:
    """Tokenizes once and renumbers the word pieces to those in use."""

    def __init__(self, tok, max_len, cache):
        self.tok, self.max_len, self.cache, self.number, self.keep = tok, max_len, cache, None, None

    def ids(self, texts):
        new = list(dict.fromkeys(t for t in texts if t not in self.cache))
        for i in range(0, len(new), 2000):
            part = new[i:i + 2000]
            for t, x in zip(part, self.tok(part, truncation=True, max_length=self.max_len)["input_ids"]):
                self.cache[t] = x if self.number is None else [self.number[p] for p in x]
        return [self.cache[t] for t in texts]

    def shrink(self, size):
        used = set(range(min(SPECIAL, size)))
        for x in self.cache.values():
            used.update(x)
        self.keep = sorted(used)
        self.number = {p: i for i, p in enumerate(self.keep)}
        for t, x in self.cache.items():
            self.cache[t] = [self.number[p] for p in x]


def batches(items, size, rng):
    """Batches of texts of similar length (little padding), in random order."""
    order = list(range(len(items)))
    if rng:
        rng.shuffle(order)
        order = [i for k in range(0, len(order), size * 50) for i in sorted(order[k:k + size * 50], key=lambda i: len(items[i][0]))]
    else:
        order.sort(key=lambda i: len(items[i][0]))
    out = [order[k:k + size] for k in range(0, len(order), size)]
    if rng:
        rng.shuffle(out)
    return out


def tensor(xs, pad, device):
    n = -(-max(map(len, xs)) // 16) * 16                    # few different shapes: the Apple GPU prepares each one anew
    ids = torch.full((len(xs), n), pad)
    mask = torch.zeros((len(xs), n), dtype=torch.long)
    for i, x in enumerate(xs):
        ids[i, :len(x)] = torch.tensor(x)
        mask[i, :len(x)] = 1
    return {"input_ids": ids.to(device), "attention_mask": mask.to(device)}


def write(path, value):
    torch.save(value, path + ".part")
    os.replace(path + ".part", path)


def cpu(state):
    return {k: v.detach().cpu().clone() for k, v in state.items()}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="jhu-clsp/mmBERT-base")
    ap.add_argument("--epochs", type=int, default=4)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--max-len", type=int, default=256, help="word pieces per text")
    ap.add_argument("--lr", type=float)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--save-minutes", type=float, default=10)
    ap.add_argument("--parts", type=int, default=2, help="compute each batch in so many parts: more parts, less memory, same result")
    ap.add_argument("--bench", action="store_true")
    ap.add_argument("--limit", type=int, help="only so many texts per epoch and test set, for a quick check of the script")
    ap.add_argument("--device", choices=["mps", "cuda", "cpu"])
    a = ap.parse_args()
    transformers.logging.set_verbosity_error()
    transformers.logging.disable_progress_bar()
    device = a.device or ("mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else None)
    if not device:
        sys.exit("PyTorch finds no GPU here. On a Mac it needs an arm64 Python. (--device cpu works, but is very slow.)")
    short = a.model.rstrip("/").split("/")[-1].lower()
    lr = a.lr or next((v for k, v in LR.items() if k in short), 2e-5)
    name = "{}{}{}".format(short, "" if a.seed == 1 else "-seed{}".format(a.seed), "-check" if a.limit else "")
    folder = os.path.join(DATA, "models", name)
    state_file, best_file = os.path.join(folder, "checkpoint.pt"), os.path.join(folder, "best.pt")
    result_file = os.path.join(results.OUT, name + ".json")
    if os.path.exists(result_file) and not (a.bench or a.limit):
        sys.exit("{} is finished (./train.sh results). To train it again, delete {}".format(name, result_file))

    print("{}: preparing the texts ...".format(name), flush=True)
    rows = data.texts()
    news, sib = data.training_rows(rows)
    if a.limit:
        rng = random.Random(0)
        news, sib = rng.sample(news, a.limit), sib[:a.limit // 20]
    tok = AutoTokenizer.from_pretrained(a.model)
    pad = tok.pad_token_id
    if pad >= SPECIAL:
        sys.exit("The padding piece of this tokenizer has number {}; raise SPECIAL in train.py".format(pad))
    dev, test = (data.tests(rows, s) for s in ("dev", "test"))
    # which epoch is best is decided on dev in the original script and in CTS
    dev = [x for x in dev if x[0]["sib"] is None and x[1] in ("native", "cts")]
    if a.limit:
        dev, test = dev[::max(1, len(dev) // a.limit)], test[::max(1, len(test) // a.limit)]
    epochs = [data.epoch(news, sib, 1000 * a.seed + e) for e in range(a.epochs)]
    texts = Texts(tok, a.max_len, {})
    for part in epochs:
        texts.ids([t for t, _ in part])
    texts.ids([x[2] for x in dev + test])
    torch.manual_seed(a.seed)                   # the new classification layer starts at random
    model = AutoModelForSequenceClassification.from_pretrained(a.model, num_labels=len(IDS), id2label=dict(enumerate(IDS)),
                                                               label2id={t: i for i, t in enumerate(IDS)}, attn_implementation="sdpa").float()
    if getattr(model.config, "reference_compile", None):
        model.config.reference_compile = False
    table = model.get_input_embeddings()
    full, full_size = table.weight.detach().clone(), model.config.vocab_size
    texts.shrink(full.shape[0])
    small = torch.nn.Embedding(len(texts.keep), full.shape[1], padding_idx=table.padding_idx, _weight=full[texts.keep].clone())
    model.set_input_embeddings(small)
    model.config.vocab_size = len(texts.keep)
    model.to(device)
    steps_epoch = -(-len(epochs[0]) // a.batch)
    total = steps_epoch * a.epochs
    print("{:,} texts per epoch, {} epochs, {:,} steps; {:,} of {:,} word pieces; {}, PyTorch {}, transformers {}".format(
        len(epochs[0]), a.epochs, total, len(texts.keep), full.shape[0], device, torch.__version__, transformers.__version__), flush=True)

    count = np.bincount([y for _, y in epochs[0]], minlength=len(IDS))
    weight = torch.tensor(np.sqrt(count.max() / np.maximum(count, 1)), dtype=torch.float32)
    weight = (weight / (weight * torch.tensor(count / count.sum(), dtype=torch.float32)).sum()).to(device)      # rare topics count more
    decay = [p for p in model.parameters() if p.ndim > 1]
    rest = [p for p in model.parameters() if p.ndim <= 1]
    opt = torch.optim.AdamW([{"params": decay, "weight_decay": 0.01}, {"params": rest, "weight_decay": 0.0}], lr=lr)
    sched = get_linear_schedule_with_warmup(opt, total // 10, total)

    def step(items):
        """One update. The batch is computed in parts, which add up to exactly the same gradient but need less memory."""
        items = sorted(items, key=lambda x: len(x[0]))
        y = torch.tensor([y for _, y in items], device=device)
        whole, size, total_loss = weight[y].sum(), -(-len(items) // a.parts), 0
        for k in range(0, len(items), size):
            out = model(**tensor([x for x, _ in items[k:k + size]], pad, device)).logits
            loss = torch.nn.functional.cross_entropy(out.float(), y[k:k + size], weight=weight, reduction="sum") / whole
            loss.backward()
            total_loss = total_loss + loss.detach()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        sched.step()
        opt.zero_grad(set_to_none=True)
        return total_loss

    def free():
        """Give back GPU memory that PyTorch keeps in reserve."""
        if device == "mps":
            torch.mps.empty_cache()

    def predict(tested):
        free()
        model.eval()
        items = [(x, 0) for x in texts.ids([x[2] for x in tested])]
        pred = [None] * len(items)
        with torch.no_grad():
            for b in batches(items, a.batch * 2, None):
                for i, k in zip(b, model(**tensor([items[i][0] for i in b], pad, device)).logits.argmax(-1).tolist()):
                    pred[i] = IDS[k]
        model.train()
        free()
        return pred

    def items_of(e):
        return list(zip(texts.ids([t for t, _ in epochs[e]]), [y for _, y in epochs[e]]))

    if a.bench:
        items = items_of(0)
        plan = batches(items, a.batch, random.Random(1))
        model.train()
        for b in plan[:5]:
            step([items[i] for i in b]).item()
        t = time.time()
        for b in plan[5:45]:
            last = step([items[i] for i in b])
        last.item()
        s = (time.time() - t) / 40
        print("{:.2f} seconds per step: about {:.1f} hours per epoch, {:.1f} hours for {} epochs, plus some minutes of scoring".format(
            s, s * steps_epoch / 3600, s * total / 3600, a.epochs))
        if device == "mps":
            print("GPU memory: {:.1f} GB of {:.1f} GB recommended".format(torch.mps.driver_allocated_memory() / 1e9, torch.mps.recommended_max_memory() / 1e9))
        return

    os.makedirs(folder, exist_ok=True)
    # a checkpoint only fits if data and settings are the same
    key = [a.model, a.epochs, a.batch, a.max_len, lr, a.seed, len(epochs[0]), len(texts.keep)]
    at, history = 0, []
    if os.path.exists(state_file):
        c = torch.load(state_file, map_location="cpu", weights_only=True)
        if c["key"] == key:
            model.load_state_dict(c["model"])
            opt.load_state_dict(c["opt"])
            sched.load_state_dict(c["sched"])
            at, history = c["at"], c["history"]
            print("going on after step {:,}".format(at), flush=True)
        else:
            sys.exit("{} was made with other settings or data. Start with the old settings or delete it.".format(state_file))
        del c

    def checkpoint():
        write(state_file, {"key": key, "model": cpu(model.state_dict()), "opt": opt.state_dict(), "sched": sched.state_dict(), "at": at, "history": history})

    stop = []
    signal.signal(signal.SIGINT, lambda *x: (stop.append(1), print("\nSaving and stopping ...", flush=True)) if not stop else os._exit(130))
    model.train()
    t0, from_step, saved = time.time(), at, time.time()
    for e in range(at // steps_epoch, a.epochs):
        items = items_of(e)
        plan = batches(items, a.batch, random.Random(a.seed * 77 + e))
        losses = []
        for k in range(at - e * steps_epoch, steps_epoch):
            torch.manual_seed(a.seed * 1000003 + at)
            losses.append(step([items[i] for i in plan[k]]))
            at += 1
            if at % 50 == 0 or k == steps_epoch - 1:
                x = torch.stack(losses).mean().item()
                losses = []
                free()
                if not math.isfinite(x):
                    sys.exit("The loss is not a number. The last checkpoint is still good; try again with --lr {:g}".format(lr / 2))
                left = (time.time() - t0) / (at - from_step) * (total - at) / 3600
                print("  epoch {}  step {:,}/{:,}  loss {:.3f}  about {:.1f} hours left".format(e + 1, at, total, x, left), flush=True)
            if stop or time.time() - saved > a.save_minutes * 60 and k < steps_epoch - 1:
                if k < steps_epoch - 1:
                    checkpoint()
                    saved = time.time()
                if stop and k < steps_epoch - 1:
                    print("Stopped after step {:,}. Start again with the same command.".format(at))
                    sys.exit(130)
        s = results.score(dev, predict(dev))["news"]
        value = sum(x["f1"] for x in s.values()) / len(s)
        print("epoch {} on dev: ".format(e + 1) + ", ".join("{} F1 {:.1%} right {:.1%}".format(k, x["f1"], x["acc"]) for k, x in s.items()), flush=True)
        if not history or value > max(history):
            write(best_file, cpu(model.state_dict()))
        history.append(value)
        checkpoint()
        saved = time.time()
        if stop:
            print("Stopped after epoch {}. Start again with the same command.".format(e + 1))
            sys.exit(130)

    model.load_state_dict(torch.load(best_file, map_location="cpu", weights_only=True))
    pred = predict(test)
    res = results.score(test, pred)
    info = {"model": a.model, "epochs": a.epochs, "batch": a.batch, "max_len": a.max_len, "lr": lr, "seed": a.seed,
            "texts": len(epochs[0]), "dev_f1": history, "device": device, "torch": torch.__version__, "transformers": transformers.__version__}
    results.save(name, info, res)
    # the complete word piece table again, with the trained rows put in
    model.to("cpu")
    full[texts.keep] = model.get_input_embeddings().weight.detach()
    model.set_input_embeddings(torch.nn.Embedding(full.shape[0], full.shape[1], padding_idx=table.padding_idx, _weight=full))
    model.config.vocab_size = full_size
    model.half().save_pretrained(folder)
    tok.save_pretrained(folder)
    for f in (state_file, best_file):
        if os.path.exists(f):
            os.remove(f)
    print("\nFinished: {}\n".format(folder))
    results.main()


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:
        if not isinstance(e, torch.OutOfMemoryError) and not any(x in str(e).lower() for x in ("out of memory", "insufficient memory", "command buffer")):
            raise
        # after this error the GPU session cannot be trusted; train.sh starts a new one from the last checkpoint
        print("\nThe GPU stopped, most likely for lack of memory. Close other programs; if it happens again and again, add --parts 4.", flush=True)
        sys.stdout.flush()
        os._exit(75)
