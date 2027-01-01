"""Batched, single-GPU inference for the synthetic experiments.

Only Engine construction imports ML packages and loads pinned Hub artifacts.
Run each engine serially. Concurrent batches would share the CUDA RNG.
elapsed_ms is the amortized synchronized batch time, never per-user latency.
"""
from copy import deepcopy
from hashlib import sha256
import json
import platform
import re
import time


MODELS = ('Qwen/Qwen3-4B-Instruct-2507', 'HuggingFaceTB/SmolLM2-1.7B-Instruct',
          'Qwen/Qwen2.5-7B-Instruct', 'allenai/OLMo-2-1124-7B-Instruct')
MAX_NEW_TOKENS = 64
MAX_BATCH = 32
BATCH_VERSION = 'l40-batch-v1'


def _identity(model, revision, requests, sampled):
    if type(sampled) is not bool:
        raise ValueError('sampled must be a boolean')
    if not isinstance(requests, list) or len(requests) > MAX_BATCH:
        raise ValueError(f'Expected a list of at most {MAX_BATCH} requests')
    for messages, seed, tag in requests:
        if type(seed) is not int or seed < 0 or not isinstance(tag, str) or not tag:
            raise ValueError('Expected a nonnegative integer seed and nonempty string tag')
        if not isinstance(messages, list) or not messages:
            raise ValueError('Expected a nonempty conversation')
        for m in messages:
            if (not isinstance(m, dict) or set(m) != {'role', 'content'} or
                    m['role'] not in ('system','user','assistant') or not isinstance(m['content'], str)):
                raise ValueError('Expected text-only role/content messages')
    data = [BATCH_VERSION, model, revision, sampled, requests]
    key = sha256(json.dumps(data, ensure_ascii=True, sort_keys=True, separators=(',', ':'),
                            allow_nan=False).encode('ascii')).hexdigest()
    # Use 60 bits so the positive integer fits torch's signed seed domain.
    return key, int(key[:15], 16) if sampled else None


def _cut(ids, eos_ids):
    """Trim the first terminal token and padding from text. Count that terminal token in usage."""
    if not ids or len(ids) > MAX_NEW_TOKENS:
        raise ValueError('Unexpected completion width')
    for i, code in enumerate(ids):
        if code in eos_ids:
            return ids[:i], i+1, 'stop'
    if len(ids) != MAX_NEW_TOKENS:
        raise ValueError('Generation stopped without an EOS or the completion limit')
    return ids, len(ids), 'length'


def _runtime():
    import torch
    import transformers
    import tokenizers
    import huggingface_hub
    return torch, transformers, tokenizers, huggingface_hub


class Engine:
    """Pinned BF16 causal language model. The outer scheduler owns checkpointing."""
    def __init__(self, model: str, revision: str):
        if model not in MODELS:
            raise ValueError(f'Unsupported model {model!r}')
        if not isinstance(revision, str) or not re.fullmatch('[0-9a-f]{40}', revision):
            raise ValueError('Use a full lowercase Hub commit hash')
        torch, hf, tokenizers, hub = _runtime()
        if not torch.cuda.is_available():
            raise RuntimeError('One CUDA GPU is required')
        self._device = torch.device('cuda:0')
        torch.cuda.set_device(self._device)
        if not torch.cuda.is_bf16_supported():
            raise RuntimeError('The selected GPU must support BF16')
        self._torch = torch
        self._model_name = model
        self._revision = revision
        opts = dict(revision=revision, trust_remote_code=False)
        tok = hf.AutoTokenizer.from_pretrained(model, **opts, use_fast=True, padding_side='left')
        tok.padding_side = 'left'
        if tok.pad_token_id is None:
            if tok.eos_token_id is None:
                raise ValueError('Tokenizer has neither pad nor EOS token')
            tok.pad_token = tok.eos_token
        template = tok.get_chat_template()
        if not isinstance(template, str) or not template.strip():
            raise ValueError('Missing chat template')
        # Avoid a device_map/accelerate dependency. Host RAM must hold the BF16 weights.
        net = hf.AutoModelForCausalLM.from_pretrained(
            model, **opts, torch_dtype=torch.bfloat16, use_safetensors=True, attn_implementation='sdpa')
        net = net.to(self._device).eval()
        rev = getattr(net.config, '_commit_hash', None)
        if rev is not None and rev != revision:
            raise ValueError('Loaded model configuration has a different revision')
        if net.dtype != torch.bfloat16:
            raise RuntimeError('Requested BF16 but loaded model reports a different precision')
        end = net.generation_config.eos_token_id
        if end is None:
            end = tok.eos_token_id
        eos = list(end) if isinstance(end, (list, tuple)) else [end]
        if not eos or any(type(t) is not int or t < 0 for t in eos):
            raise ValueError('Bad model EOS configuration')
        self._eos = frozenset(eos)
        self._tok = tok
        self._net = net
        self._limit = min(int(net.config.max_position_embeddings), int(tok.model_max_length))
        # Supplying a fresh config with use_model_defaults=False prevents inherited
        # top-k, top-p or repetition settings from changing the two decoding arms.
        common = dict(max_new_tokens=MAX_NEW_TOKENS, num_beams=1, num_return_sequences=1,
                      eos_token_id=eos, pad_token_id=tok.pad_token_id,
                      bos_token_id=tok.bos_token_id, use_cache=True, return_dict_in_generate=False)
        self._configs = {
            False: hf.GenerationConfig(**common, do_sample=False),
            True: hf.GenerationConfig(**common, do_sample=True, temperature=0.7,
                                      top_k=0, top_p=1.0, repetition_penalty=1.0)}
        gpu = torch.cuda.get_device_properties(self._device)
        self._info = dict(
            model=model, revision=revision, loaded_config_revision=rev,
            tokenizer_revision=revision, tokenizer_class=type(tok).__name__,
            chat_template_sha256=sha256(template.encode('utf8')).hexdigest(),
            torch=str(torch.__version__), transformers=str(hf.__version__),
            python=platform.python_version(), tokenizers=str(tokenizers.__version__),
            huggingface_hub=str(hub.__version__), cuda=str(torch.version.cuda),
            device=str(self._device), gpu=gpu.name, gpu_bytes=int(gpu.total_memory),
            precision='bfloat16', attention='sdpa', padding_side='left',
            context_limit=self._limit, max_new_tokens=MAX_NEW_TOKENS,
            pad_token_id=tok.pad_token_id, eos_token_ids=eos, max_batch_size=MAX_BATCH,
            chat='Native template with generation prompt. No extra special tokens or truncation.',
            output='Raw decoded continuation excluding first EOS and subsequent padding. No format repair.',
            token_accounting='Unpadded input plus generated tokens through first EOS inclusive.',
            latency='elapsed_ms = synchronized batch wall time / batch size. Includes rendering, tokenization, '
                    'device transfer, generation and decoding. Excludes model loading and checkpoint writes.',
            greedy=dict(do_sample=False, num_beams=1),
            sampled=dict(do_sample=True, temperature=0.7, top_p=1.0, top_k=0, repetition_penalty=1.0),
            batch_version=BATCH_VERSION,
            seed_policy='For sampled decoding, seed CUDA and CPU once per ordered batch using the first '
                        '60 SHA-256 bits of compact sorted ASCII JSON [batch_version, model, revision, '
                        'sampled, [[messages, seed, tag], ...]]. Preserve batch membership and order. '
                        'No independent row seeds or guarantee of identical GPU arithmetic across builds.')
        # Fail immediately if a dependency exposes non-serializable metadata.
        json.dumps(self._info, allow_nan=False)

    def metadata(self):
        return deepcopy(self._info)

    def generate(self, requests: list, sampled: bool) -> list[dict]:
        batch_id, batch_seed = _identity(self._model_name, self._revision, requests, sampled)
        if not requests:
            return []
        torch = self._torch
        tok = self._tok
        torch.cuda.synchronize(self._device)
        start = time.perf_counter_ns()
        prompts = [tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
                   for messages, _, _ in requests]
        features = tok(prompts, return_tensors='pt', padding=True, truncation=False,
                       add_special_tokens=False, return_attention_mask=True)
        inputs, mask = features['input_ids'], features['attention_mask']
        width = inputs.shape[1]
        if width + MAX_NEW_TOKENS > self._limit:
            raise ValueError(f'Input width {width} plus answer budget exceeds context {self._limit}')
        prompt_lengths = mask.sum(dim=1).tolist()
        with torch.inference_mode(), torch.random.fork_rng(devices=[0], enabled=sampled):
            if sampled:
                torch.random.default_generator.manual_seed(batch_seed)
                torch.cuda.manual_seed(batch_seed)
            sequences = self._net.generate(input_ids=inputs.to(self._device),
                                           attention_mask=mask.to(self._device),
                                           generation_config=self._configs[sampled],
                                           use_model_defaults=False)
            # For every row the output starts at the padded batch width, not at
            # that row's attention-mask sum. Empty replies remain empty strings.
            tails = sequences[:, width:].cpu().tolist()
        cuts = [_cut(ids, self._eos) for ids in tails]
        texts = tok.batch_decode([entry[0] for entry in cuts], skip_special_tokens=False,
                                 clean_up_tokenization_spaces=False)
        torch.cuda.synchronize(self._device)
        ms = (time.perf_counter_ns()-start)/1e6
        n = len(requests)
        return [dict(raw=raw, tokens=nt+count, prompt_tokens=nt, completion_tokens=count,
                     elapsed_ms=ms/n, batch_elapsed_ms=ms, batch_id=batch_id, batch_index=i,
                     batch_size=n, batch_seed=batch_seed, finish_reason=reason,
                     returned_model=self._model_name)
                for i, raw, nt, (_, count, reason) in zip(range(n), texts, prompt_lengths, cuts, strict=True)]
