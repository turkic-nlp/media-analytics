"""Fine-tune mmBERT to find names (PER, LOC, ORG, EVENT, MISC). Made for one Apple GPU; also runs on NVIDIA.

    python train_names.py --bench           # how long an epoch takes here, trains nothing
    python train_names.py                   # every article in its original script, in CTS and some in Cyrillic, see script_plan in labels.py

Stop with Ctrl-C and start again with the same command: training goes on where it stopped. After every epoch the model is scored on dev;
the best epoch is kept and scored on test once at the end, in every script. Results: data/results/<name>.json, model: data/models/<name>/
"""
import argparse
import math
import os
import random
import signal
import sys
import time

import torch
import transformers
from transformers import AutoModelForTokenClassification, AutoTokenizer, get_linear_schedule_with_warmup

import scores
from data import DATA, in_all_scripts
from labels import LABELS, decode, labels_of, piece_labels, script_plan, windows, word_labels

LR = {"mmbert": 3e-5, "xlm-roberta": 2e-5}
SPECIAL = 16                                    # the first word pieces hold padding, mask etc.; they keep their numbers


class Texts:
    """Tokenizes every text once and renumbers the word pieces to those in use."""

    def __init__(self, tok, max_len):
        self.tok, self.max_len, self.cache, self.number, self.keep = tok, max_len, {}, None, None

    def get(self, text, spans, unsure):
        """(words, [(word pieces, label per piece, [(piece, word)]), ...]): a long text has several parts"""
        if text not in self.cache:
            words = word_labels(text, spans, unsure)
            self.cache[text] = words, [(ids if self.number is None else [self.number[p] for p in ids], piece_labels(len(ids), first, words), first)
                                       for ids, first in windows(self.tok.backend_tokenizer, text, words, self.max_len)]
        return self.cache[text]

    def shrink(self, size):
        used = set(range(min(SPECIAL, size)))
        for _, parts in self.cache.values():
            for x in parts:
                used.update(x[0])
        self.keep = sorted(used)
        self.number = {p: i for i, p in enumerate(self.keep)}
        self.cache = {t: (words, [([self.number[p] for p in x[0]], *x[1:]) for x in parts]) for t, (words, parts) in self.cache.items()}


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


def tensor(items, pad, device):
    n = -(-max(len(x[0]) for x in items) // 16) * 16        # few different shapes: the Apple GPU prepares each one anew
    ids, mask, y = torch.full((len(items), n), pad), torch.zeros((len(items), n), dtype=torch.long), torch.full((len(items), n), -100)
    for i, x in enumerate(items):
        k = len(x[0])
        ids[i, :k], mask[i, :k], y[i, :k] = torch.tensor(x[0]), 1, torch.tensor(x[1])
    return {"input_ids": ids.to(device), "attention_mask": mask.to(device)}, y.to(device)


def write(path, value):
    torch.save(value, path + ".part")
    os.replace(path + ".part", path)


def cpu(state):
    return {k: v.detach().cpu().clone() for k, v in state.items()}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="jhu-clsp/mmBERT-base")
    ap.add_argument("--epochs", type=int, default=3, help="an article is seen two or three times per epoch, once in each script")
    ap.add_argument("--batch", type=int, default=16, help="parts of texts per step")
    ap.add_argument("--at-once", type=int, default=8, help="parts that are in the GPU at the same time; fewer need less memory and change nothing else")
    ap.add_argument("--max-len", type=int, default=256, help="word pieces per part; longer texts are divided at the end of a sentence")
    ap.add_argument("--lr", type=float)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--save-minutes", type=float, default=10)
    ap.add_argument("--bench", action="store_true")
    ap.add_argument("--limit", type=int, help="only so many texts, for a quick check of the script")
    ap.add_argument("--device", choices=["mps", "cuda", "cpu"])
    a = ap.parse_args()
    transformers.logging.set_verbosity_error()
    transformers.logging.disable_progress_bar()
    device = a.device or ("mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else None)
    if not device:
        sys.exit("PyTorch finds no GPU here. On a Mac it needs an arm64 Python. (--device cpu works, but is very slow.)")
    short = os.path.basename(a.model.rstrip("/")).lower()
    lr = a.lr or next((v for k, v in LR.items() if k in short), 2e-5)
    name = "{}{}{}".format(short, "" if a.seed == 1 else "-seed{}".format(a.seed), "-check" if a.limit else "")
    folder = os.path.join(DATA, "models", name)
    state_file, best_file = os.path.join(folder, "checkpoint.pt"), os.path.join(folder, "best.pt")
    if os.path.exists(os.path.join(scores.OUT, name + ".json")) and not (a.bench or a.limit):
        sys.exit("{} is finished (./train.sh results). To train it again, delete data/results/{}.json".format(name, name))
    print("{}: preparing the texts ...".format(name), flush=True)
    rows = in_all_scripts()
    part = {s: [r for r in rows if r["split"] == s][:a.limit] for s in ("train", "dev", "test")}
    tests = {s: [(k, r["lang"], *v) for r in part[s] for k, v in r["text"].items()] for s in ("dev", "test")}
    # which epoch is best is decided on dev in the original script and in CTS
    tests["dev"] = [x for x in tests["dev"] if x[0] in ("native", "cts")]
    tok = AutoTokenizer.from_pretrained(a.model)
    pad = tok.pad_token_id
    if pad >= SPECIAL:
        sys.exit("The padding piece of this tokenizer has number {}; raise SPECIAL in train.py".format(pad))
    texts = Texts(tok, a.max_len)
    epochs, times = [], {}
    for e in range(a.epochs):
        plan = script_plan(part["train"], random.Random(1000 * a.seed + e))
        epochs.append([r["text"][k] for r in part["train"] for k in plan[r["id"]]])
        for v in epochs[-1]:
            texts.get(*v)
        if not e:
            for k in (k for x in plan.values() for k in x):
                times[k] = times.get(k, 0) + 1
    for x in tests["dev"] + tests["test"]:
        texts.get(*x[2:])
    torch.manual_seed(a.seed)                   # the new classification layer starts at random
    model = AutoModelForTokenClassification.from_pretrained(a.model, num_labels=len(LABELS), id2label=dict(enumerate(LABELS)),
                                                            label2id={t: i for i, t in enumerate(LABELS)}, attn_implementation="sdpa").float()
    if getattr(model.config, "reference_compile", None):
        model.config.reference_compile = False
    # word pieces that no text of ours uses are left out during training; the saved model has the complete table again
    table = model.get_input_embeddings()
    full, full_size = table.weight.detach().clone(), model.config.vocab_size
    texts.shrink(full.shape[0])
    model.set_input_embeddings(torch.nn.Embedding(len(texts.keep), full.shape[1], padding_idx=table.padding_idx, _weight=full[texts.keep].clone()))
    model.config.vocab_size = len(texts.keep)
    model.to(device)
    sizes = [-(-sum(len(texts.get(*v)[1]) for v in x) // a.batch) for x in epochs]         # steps per epoch
    total = sum(sizes)
    lost = sum(len({k for p in parts for _, k in p[2]}) < len(words) for words, parts in texts.cache.values())
    print("{:,} training articles, per epoch in: {}".format(len(part["train"]), ", ".join("{} {:,}".format(k, n) for k, n in times.items())))
    print("{:,} texts in {:,} parts per epoch, {} epochs, {:,} steps; {:,} of {:,} word pieces; words lost in {} texts; {}, PyTorch {}, transformers {}".format(
        len(epochs[0]), sum(len(texts.get(*v)[1]) for v in epochs[0]), a.epochs, total, len(texts.keep), full.shape[0], lost, device, torch.__version__,
        transformers.__version__), flush=True)
    decay, rest = [p for p in model.parameters() if p.ndim > 1], [p for p in model.parameters() if p.ndim <= 1]
    opt = torch.optim.AdamW([{"params": decay, "weight_decay": 0.01}, {"params": rest, "weight_decay": 0.0}], lr=lr)
    sched = get_linear_schedule_with_warmup(opt, max(1, total // 10), total)

    def full_memory(e):
        """75 tells train.sh to go on from the last checkpoint with fewer parts at once"""
        if "memory" in str(e).lower():
            print("Not enough GPU memory with {} parts at once.".format(a.at_once), file=sys.stderr, flush=True)
            sys.stdout.flush()
            os._exit(75)
        raise e

    def step(items):
        try:
            n, loss = max(1, sum(v != -100 for x in items for v in x[1])), 0
            for i in range(0, len(items), a.at_once):
                x, y = tensor(items[i:i + a.at_once], pad, device)
                part = torch.nn.functional.cross_entropy(model(**x).logits.float().flatten(0, 1), y.flatten(), ignore_index=-100, reduction="sum") / n
                part.backward()
                loss = loss + part.detach()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
            opt.zero_grad(set_to_none=True)
            return loss
        except RuntimeError as e:
            full_memory(e)

    def evaluate(tested):
        if device == "mps":
            torch.mps.empty_cache()
        model.eval()
        got = [texts.get(*x[2:]) for x in tested]
        items, labels = [(i, p) for i, (_, parts) in enumerate(got) for p in parts], [[0] * len(words) for words, _ in got]
        try:
            with torch.no_grad():
                for b in batches([p for _, p in items], a.at_once * 2, None):
                    best = model(**tensor([items[j][1] for j in b], pad, device)[0]).logits.argmax(-1).tolist()
                    for j, y in zip(b, best):
                        i, p = items[j]
                        own = labels_of(got[i][0], p[2], y)
                        for _, k in p[2]:
                            labels[i][k] = own[k]
        except RuntimeError as e:
            full_memory(e)
        out = [decode(words, y) for (words, _), y in zip(got, labels)]
        model.train()
        if device == "mps":
            torch.mps.empty_cache()
        # borders of the gold names are those of the words, as for the predicted ones ("№ 5 mektep" starts at 5)
        gold = [decode(words, [w[2] for w in words]) for words, _ in got]
        return scores.score([(g, lang, s, u, o) for (g, lang, _, _, u), s, o in zip(tested, gold, out)])

    if a.bench:
        items = [p for v in epochs[0] for p in texts.get(*v)[1]]
        plan = batches(items, a.batch, random.Random(1))
        model.train()
        for b in plan[:5]:
            step([items[i] for i in b]).item()
        t = time.time()
        for b in plan[5:45]:
            last = step([items[i] for i in b])
        last.item()
        s = (time.time() - t) / len(plan[5:45])
        print("{:.2f} seconds per step: about {:.1f} hours per epoch, {:.1f} hours for {} epochs, plus some minutes of scoring".format(s, s * sizes[0] / 3600, s * total / 3600, a.epochs))
        return

    os.makedirs(folder, exist_ok=True)
    key = [a.model, a.epochs, a.batch, a.max_len, lr, a.seed, sizes, len(texts.keep)]
    at, history = 0, []
    if os.path.exists(state_file):
        c = torch.load(state_file, map_location="cpu", weights_only=True)
        if c["key"] != key:
            sys.exit("{} was made with other settings or data. Start with the old settings or delete it.".format(state_file))
        model.load_state_dict(c["model"])
        opt.load_state_dict(c["opt"])
        sched.load_state_dict(c["sched"])
        at, history = c["at"], c["history"]
        print("going on after step {:,}".format(at), flush=True)
        del c

    def checkpoint():
        write(state_file, {"key": key, "model": cpu(model.state_dict()), "opt": opt.state_dict(), "sched": sched.state_dict(), "at": at, "history": history})

    stop = []
    signal.signal(signal.SIGINT, lambda *x: (stop.append(1), print("\nSaving and stopping ...", flush=True)) if not stop else os._exit(130))
    model.train()
    t0, from_step, saved = time.time(), at, time.time()
    for e in range(a.epochs):
        begin, steps_epoch = sum(sizes[:e]), sizes[e]
        if at >= begin + steps_epoch and len(history) > e:
            continue
        items = [p for v in epochs[e] for p in texts.get(*v)[1]]
        plan, losses = batches(items, a.batch, random.Random(a.seed * 77 + e)), []
        for k in range(at - begin, steps_epoch):
            torch.manual_seed(a.seed * 1000003 + at)
            losses.append(step([items[i] for i in plan[k]]))
            at += 1
            last = k == steps_epoch - 1
            if at % 50 == 0 or last:
                x, losses = torch.stack(losses).mean().item(), []
                if not math.isfinite(x):
                    sys.exit("The loss is not a number. The last checkpoint is still good; try again with --lr {:g}".format(lr / 2))
                left = (time.time() - t0) / (at - from_step) * (total - at) / 3600
                print("  epoch {}  step {:,}/{:,}  loss {:.3f}  about {:.1f} hours left".format(e + 1, at, total, x, left), flush=True)
            if device == "mps" and at % 100 == 0:
                torch.mps.empty_cache()
            if not last and (stop or time.time() - saved > a.save_minutes * 60):
                checkpoint()
                saved = time.time()
                if stop:
                    print("Stopped after step {:,}. Start again with the same command.".format(at))
                    sys.exit(130)
        s = evaluate(tests["dev"])
        value = sum(x["all"]["f1"] for x in s.values()) / max(1, len(s))
        print("epoch {} on dev: ".format(e + 1) + ", ".join("{} F1 {:.1%}".format(k, x["all"]["f1"]) for k, x in s.items()), flush=True)
        if not history or value > max(history):
            write(best_file, cpu(model.state_dict()))
        history.append(value)
        checkpoint()
        saved = time.time()
        if stop:
            print("Stopped after epoch {}. Start again with the same command.".format(e + 1))
            sys.exit(130)

    model.load_state_dict(torch.load(best_file, map_location="cpu", weights_only=True))
    res = evaluate(tests["test"])
    # the complete word piece table again, with the trained rows put in
    model.to("cpu")
    full[texts.keep] = model.get_input_embeddings().weight.detach()
    model.set_input_embeddings(torch.nn.Embedding(full.shape[0], full.shape[1], padding_idx=table.padding_idx, _weight=full))
    model.config.vocab_size = full_size
    model.half().save_pretrained(folder)
    tok.save_pretrained(folder)
    scores.save(name, {"model": a.model, "epochs": a.epochs, "batch": a.batch, "max_len": a.max_len, "lr": lr, "seed": a.seed, "texts": len(epochs[0]),
                       "dev_f1": history, "device": device, "torch": torch.__version__, "transformers": transformers.__version__}, res)
    for f in (state_file, best_file):
        if os.path.exists(f):
            os.remove(f)
    print("\nFinished: {}\n".format(folder))
    scores.main()


if __name__ == "__main__":
    main()
