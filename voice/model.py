"""The voice: one class with five parts, and the judge that helps it learn.

    Voice   TextEncoder        a Transformer that reads the sounds of the sentence
            DurationPredictor  how long each sound lasts
            Flow               moves between "how the text looks" and "how the sound looks"
            PosteriorEncoder   listens to a recording (only while learning)
            Decoder            makes the sound wave
    Judge   says whether a sound is a recording or made by the voice (only while learning)

The method is VITS (Kim, Kong and Son, 2021, https://arxiv.org/abs/2106.06103). The
sizes and the names of the layers are those of the starting voice (see voice/base.py),
so that its numbers fit in here.

Shapes: b = sentences at once, c = channels, s = sounds of the text, t = moments of time.
A mask is 1 where a sentence has content and 0 where it is only filled up.
"""

import math

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn
from torch.nn.utils.parametrizations import weight_norm

CHANNELS = 192    # numbers that describe one sound, or one moment of time
HEADS = 2         # attention looks at the sentence in 2 ways at once
WINDOW = 4        # attention knows the exact distance up to 4 places away
BINS = 513        # pitch rows of the picture the PosteriorEncoder sees
HOP = 256         # audio values per moment of time
SEGMENT = 32      # moments per clip that the Decoder practises on in one step


def make_mask(lengths: torch.Tensor, size: int) -> torch.Tensor:
    return (torch.arange(size, device=lengths.device)[None] < lengths[:, None])[:, None].float()


# ---------------------------------------------------------------- TextEncoder

class Norm(nn.Module):
    """Keeps the numbers in a healthy range."""
    def __init__(self, channels: int):
        super().__init__()
        self.gamma = nn.Parameter(torch.ones(channels))
        self.beta = nn.Parameter(torch.zeros(channels))

    def forward(self, x):
        return F.layer_norm(x.transpose(1, -1), self.gamma.shape, self.gamma, self.beta, 1e-5).transpose(1, -1)


class Attention(nn.Module):
    """Every sound asks all others: how much do you matter for me? Softmax shares out 100%."""
    def __init__(self):
        super().__init__()
        self.conv_q, self.conv_k, self.conv_v, self.conv_o = (nn.Conv1d(CHANNELS, CHANNELS, 1) for _ in range(4))
        size = CHANNELS // HEADS
        self.emb_rel_k = nn.Parameter(torch.randn(1, 2 * WINDOW + 1, size) * size**-0.5)
        self.emb_rel_v = nn.Parameter(torch.randn(1, 2 * WINDOW + 1, size) * size**-0.5)
        self.drop = nn.Dropout(0.1)  # Bernoulli: switches off 10% at random while learning

    def forward(self, x, mask):
        b, c, s = x.shape
        q, k, v = (conv(x).view(b, HEADS, c // HEADS, s).transpose(2, 3)
                   for conv in (self.conv_q, self.conv_k, self.conv_v))
        place = torch.arange(s, device=x.device)
        distance = place[None] - place[:, None]
        near = (distance.abs() <= WINDOW)[..., None].to(x.dtype)
        distance = distance.clamp(-WINDOW, WINDOW) + WINDOW
        near_k, near_v = self.emb_rel_k[0][distance] * near, self.emb_rel_v[0][distance] * near
        score = q @ k.transpose(2, 3) + (q.unsqueeze(3) @ near_k.transpose(1, 2)).squeeze(3)
        score = score / math.sqrt(c // HEADS)
        score = score.masked_fill(mask.unsqueeze(2) * mask.unsqueeze(3) == 0, -1e4)
        share = self.drop(torch.softmax(score, dim=-1))
        out = share @ v + (share.unsqueeze(3) @ near_v).squeeze(3)
        return self.conv_o(out.transpose(2, 3).reshape(b, c, s))


class FeedForward(nn.Module):
    def __init__(self):
        super().__init__()
        self.conv_1 = nn.Conv1d(CHANNELS, 4 * CHANNELS, 3, padding=1)
        self.conv_2 = nn.Conv1d(4 * CHANNELS, CHANNELS, 3, padding=1)
        self.drop = nn.Dropout(0.1)

    def forward(self, x, mask):
        return self.conv_2(self.drop(torch.relu(self.conv_1(x * mask))) * mask) * mask


class Transformer(nn.Module):
    def __init__(self, layers: int = 6):
        super().__init__()
        self.attn_layers = nn.ModuleList(Attention() for _ in range(layers))
        self.norm_layers_1 = nn.ModuleList(Norm(CHANNELS) for _ in range(layers))
        self.ffn_layers = nn.ModuleList(FeedForward() for _ in range(layers))
        self.norm_layers_2 = nn.ModuleList(Norm(CHANNELS) for _ in range(layers))
        self.drop = nn.Dropout(0.1)

    def forward(self, x, mask):
        x = x * mask
        for attend, norm_1, think, norm_2 in zip(self.attn_layers, self.norm_layers_1,
                                                 self.ffn_layers, self.norm_layers_2):
            x = norm_1(x + self.drop(attend(x, mask)))
            x = norm_2(x + self.drop(think(x, mask)))
        return x * mask


class TextEncoder(nn.Module):
    """Gives a normal distribution (a mean and a spread) for every sound of the text."""
    def __init__(self, symbols: int):
        super().__init__()
        self.emb = nn.Embedding(symbols, CHANNELS)
        nn.init.normal_(self.emb.weight, 0, CHANNELS**-0.5)
        self.encoder = Transformer()
        self.proj = nn.Conv1d(CHANNELS, 2 * CHANNELS, 1)

    def forward(self, ids, mask):
        x = self.encoder((self.emb(ids) * math.sqrt(CHANNELS)).transpose(1, 2), mask)
        mean, log_spread = (self.proj(x) * mask).chunk(2, dim=1)
        return x, mean, log_spread


# ------------------------------------------------- PosteriorEncoder and Flow

class WaveNet(nn.Module):
    """Convolutions that listen to a piece of time around each moment."""
    def __init__(self, layers: int):
        super().__init__()
        self.in_layers = nn.ModuleList(
            weight_norm(nn.Conv1d(CHANNELS, 2 * CHANNELS, 5, padding=2)) for _ in range(layers))
        self.res_skip_layers = nn.ModuleList(
            weight_norm(nn.Conv1d(CHANNELS, CHANNELS * (2 if i < layers - 1 else 1), 1)) for i in range(layers))

    def forward(self, x, mask):
        total = torch.zeros_like(x)
        for listen, share in zip(self.in_layers, self.res_skip_layers):
            a, b = listen(x).chunk(2, dim=1)
            out = share(torch.tanh(a) * torch.sigmoid(b))
            if out.shape[1] > CHANNELS:
                more, out = out.chunk(2, dim=1)
                x = (x + more) * mask
            total = total + out
        return total * mask


class PosteriorEncoder(nn.Module):
    """Turns the picture of a recording into the hidden sound."""
    def __init__(self):
        super().__init__()
        self.pre = nn.Conv1d(BINS, CHANNELS, 1)
        self.enc = WaveNet(16)
        self.proj = nn.Conv1d(CHANNELS, 2 * CHANNELS, 1)

    def forward(self, picture, mask):
        x = self.enc(self.pre(picture) * mask, mask)
        mean, log_spread = (self.proj(x) * mask).chunk(2, dim=1)
        hidden = (mean + torch.randn_like(mean) * log_spread.exp()) * mask
        return hidden, log_spread


class Coupling(nn.Module):
    """Shifts one half of the numbers by an amount read from the other half: easy to undo."""
    def __init__(self):
        super().__init__()
        self.pre = nn.Conv1d(CHANNELS // 2, CHANNELS, 1)
        self.enc = WaveNet(4)
        self.post = nn.Conv1d(CHANNELS, CHANNELS // 2, 1)
        nn.init.zeros_(self.post.weight)
        nn.init.zeros_(self.post.bias)

    def forward(self, x, mask, back: bool):
        fixed, moved = x.chunk(2, dim=1)
        shift = self.post(self.enc(self.pre(fixed) * mask, mask)) * mask
        return torch.cat([fixed, (moved - shift if back else moved + shift) * mask], dim=1)


class Flow(nn.Module):
    def __init__(self):
        super().__init__()
        # The empty places are where the halves change sides.
        self.flows = nn.ModuleList(Coupling() if i % 2 == 0 else nn.Identity() for i in range(8))

    def forward(self, x, mask, back: bool = False):
        for step in list(self.flows)[-2::-2] if back else list(self.flows)[::2]:
            if back:
                x = step(x.flip(1), mask, True)
            else:
                x = step(x, mask, False).flip(1)
        return x


# ---------------------------------------------------------- DurationPredictor

def spline(x, widths, heights, slopes, back: bool, bound: float = 5.0):
    """A smooth curve through 10 pieces that only goes up, so it can be undone.

    Outside -5..5 the curve is a straight line. Returns y and log(dy/dx).
    (Neural Spline Flows, Durkan and others, 2019, https://arxiv.org/abs/1906.04032)
    """
    inside = (x >= -bound) & (x <= bound)
    x_in = x.clamp(-bound, bound)
    least, count = 1e-3, widths.shape[-1]

    def corners(sizes):
        sizes = least + (1 - least * count) * torch.softmax(sizes, dim=-1)
        edges = F.pad(torch.cumsum(sizes, dim=-1)[..., :-1], (1, 1), value=0.0)
        edges = 2 * bound * edges - bound
        return torch.cat([edges[..., :-1], torch.full_like(edges[..., :1], bound)], dim=-1)

    xs, ys = corners(widths), corners(heights)
    slopes = least + F.softplus(F.pad(slopes, (1, 1), value=math.log(math.exp(1 - least) - 1)))
    edges = ys if back else xs
    piece = ((x_in[..., None] >= edges[..., :-1]).sum(-1, keepdim=True) - 1).clamp(0, count - 1)

    def at(values, shift: int = 0):
        return values.gather(-1, piece + shift)[..., 0]

    x0, width = at(xs), at(xs, 1) - at(xs)
    y0, height = at(ys), at(ys, 1) - at(ys)
    d0, d1, steep = at(slopes), at(slopes, 1), height / width
    bend = d0 + d1 - 2 * steep
    if back:
        gap = x_in - y0
        a = gap * bend + height * (steep - d0)
        b = height * d0 - gap * bend
        c = -steep * gap
        part = 2 * c / (-b - torch.sqrt((b * b - 4 * a * c).clamp_min(0)))
        out = part * width + x0
    else:
        part = (x_in - x0) / width
        out = y0 + height * (steep * part**2 + d0 * part * (1 - part)) / (steep + bend * part * (1 - part))
    middle = part * (1 - part)
    grow = steep**2 * (d1 * part**2 + 2 * steep * middle + d0 * (1 - part) ** 2)
    log_slope = torch.log(grow) - 2 * torch.log(steep + bend * middle)
    return torch.where(inside, out, x), torch.where(inside, -log_slope if back else log_slope, 0.0)


class Convs(nn.Module):
    """Three small convolutions that look further away each time."""
    def __init__(self, drop: float = 0.0):
        super().__init__()
        self.convs_sep = nn.ModuleList(
            nn.Conv1d(CHANNELS, CHANNELS, 3, groups=CHANNELS, dilation=3**i, padding=3**i) for i in range(3))
        self.convs_1x1 = nn.ModuleList(nn.Conv1d(CHANNELS, CHANNELS, 1) for _ in range(3))
        self.norms_1 = nn.ModuleList(Norm(CHANNELS) for _ in range(3))
        self.norms_2 = nn.ModuleList(Norm(CHANNELS) for _ in range(3))
        self.drop = nn.Dropout(drop)

    def forward(self, x, mask):
        for sep, norm_1, mix, norm_2 in zip(self.convs_sep, self.norms_1, self.convs_1x1, self.norms_2):
            y = F.gelu(norm_1(sep(x * mask)))
            x = x + self.drop(F.gelu(norm_2(mix(y))))
        return x * mask


class Scale(nn.Module):
    def __init__(self):
        super().__init__()
        self.m = nn.Parameter(torch.zeros(2, 1))
        self.logs = nn.Parameter(torch.zeros(2, 1))

    def forward(self, x, mask, about, back: bool):
        if back:
            return (x - self.m) * torch.exp(-self.logs) * mask, None
        return (self.m + torch.exp(self.logs) * x) * mask, (self.logs * mask).sum((1, 2))


class Curve(nn.Module):
    def __init__(self):
        super().__init__()
        self.pre = nn.Conv1d(1, CHANNELS, 1)
        self.convs = Convs()
        self.proj = nn.Conv1d(CHANNELS, 29, 1)  # 10 widths, 10 heights, 9 slopes
        nn.init.zeros_(self.proj.weight)
        nn.init.zeros_(self.proj.bias)

    def forward(self, x, mask, about, back: bool):
        fixed, moved = x.chunk(2, dim=1)
        shape = (self.proj(self.convs(self.pre(fixed) + about, mask)) * mask).transpose(1, 2)[:, None]
        widths, heights, slopes = shape.split([10, 10, 9], dim=-1)
        size = math.sqrt(CHANNELS)
        moved, log_slope = spline(moved, widths / size, heights / size, slopes, back)
        return torch.cat([fixed, moved], dim=1) * mask, (log_slope * mask).sum((1, 2))


def curves() -> nn.ModuleList:
    """One Scale, then four Curves; after each Curve the two rows change places."""
    return nn.ModuleList([Scale(), *(Curve() if i % 2 == 0 else nn.Identity() for i in range(8))])


class DurationPredictor(nn.Module):
    """Learns the probability of each length, so the rhythm is not always the same."""
    def __init__(self):
        super().__init__()
        self.pre, self.proj = nn.Conv1d(CHANNELS, CHANNELS, 1), nn.Conv1d(CHANNELS, CHANNELS, 1)
        self.convs = Convs(drop=0.5)
        self.flows = curves()
        self.post_pre, self.post_proj = nn.Conv1d(1, CHANNELS, 1), nn.Conv1d(CHANNELS, CHANNELS, 1)
        self.post_convs = Convs(drop=0.5)
        self.post_flows = curves()

    def read(self, x, mask):
        return self.proj(self.convs(self.pre(x.detach()), mask)) * mask

    def forward(self, x, mask, lengths):
        """How surprising the real lengths are (lower is better)."""
        def run(flows, z, about):
            total = 0
            for i, flow in enumerate(flows):
                if i == 0 or i % 2:
                    z, log_slope = flow(z, mask, about, False)
                    total = total + log_slope
                    z = z.flip(1) if i else z
            return z, total

        def surprise(z):
            return (0.5 * (math.log(2 * math.pi) + z**2) * mask).sum((1, 2))

        x = self.read(x, mask)
        real = self.post_proj(self.post_convs(self.post_pre(lengths), mask)) * mask
        # Lengths are whole numbers; a little learned noise makes them smooth.
        noise = torch.randn(x.shape[0], 2, x.shape[2], device=x.device) * mask
        z, slope_q = run(self.post_flows, noise, x + real)
        u, extra = z.chunk(2, dim=1)
        slope_q = slope_q + ((F.logsigmoid(u) + F.logsigmoid(-u)) * mask).sum((1, 2))
        log_length = torch.log(((lengths - torch.sigmoid(u)) * mask).clamp_min(1e-5)) * mask
        z, slope_p = run(self.flows, torch.cat([log_length, extra], dim=1), x)
        slope_p = slope_p - log_length.sum((1, 2))
        return surprise(z) - slope_p - surprise(noise) - slope_q

    def draw(self, x, mask, noise: float):
        """Draw a length (as a logarithm) for every sound."""
        x = self.read(x, mask)
        z = torch.randn(x.shape[0], 2, x.shape[2], device=x.device, dtype=x.dtype) * noise * mask
        for i in (7, 5, 3):  # the first Curve does not touch the lengths
            z, _ = self.flows[i](z.flip(1), mask, x, True)
        z, _ = self.flows[0](z.flip(1), mask, x, True)
        return z[:, :1]


# -------------------------------------------------------------------- Decoder

class ResBlock(nn.Module):
    def __init__(self, channels: int, kernel: int, dilations: tuple[int, int]):
        super().__init__()
        self.convs = nn.ModuleList(weight_norm(nn.Conv1d(
            channels, channels, kernel, dilation=d, padding=d * (kernel - 1) // 2)) for d in dilations)

    def forward(self, x):
        for conv in self.convs:
            x = x + conv(F.leaky_relu(x, 0.1))
        return x


class Decoder(nn.Module):
    """Makes 8 x 8 x 4 = 256 audio values from every moment (HiFi-GAN)."""
    def __init__(self):
        super().__init__()
        self.conv_pre = nn.Conv1d(CHANNELS, 256, 7, padding=3)
        self.ups, self.resblocks = nn.ModuleList(), nn.ModuleList()
        channels = 256
        for rate in (8, 8, 4):
            self.ups.append(weight_norm(nn.ConvTranspose1d(
                channels, channels // 2, 2 * rate, rate, padding=rate // 2)))
            channels //= 2
            for kernel, dilations in ((3, (1, 2)), (5, (2, 6)), (7, (3, 12))):
                self.resblocks.append(ResBlock(channels, kernel, dilations))
        self.conv_post = nn.Conv1d(channels, 1, 7, padding=3, bias=False)

    def forward(self, x):
        x = self.conv_pre(x)
        for i, up in enumerate(self.ups):
            x = up(F.leaky_relu(x, 0.1))
            x = sum(block(x) for block in self.resblocks[3 * i : 3 * i + 3]) / 3
        return torch.tanh(self.conv_post(F.leaky_relu(x)))


# ---------------------------------------------------------------------- Voice

def align(score: np.ndarray) -> np.ndarray:
    """Maximum likelihood: which sound is spoken at which moment? Returns moments per sound.

    score[s, t] says how well sound s fits moment t. The order of the sounds is
    fixed and none may be left out. See lessons/01_durations.py.
    """
    sounds, moments = score.shape
    best = np.full(sounds, -np.inf)
    best[0] = score[0, 0]
    moved = np.zeros((moments, sounds), bool)
    for t in range(1, moments):
        before = np.concatenate([[-np.inf], best[:-1]])
        moved[t] = before > best
        best = np.maximum(before, best) + score[:, t]
    counts, s = np.zeros(sounds, int), sounds - 1
    for t in range(moments - 1, -1, -1):
        counts[s] += 1
        s -= moved[t, s]
    return counts


class Voice(nn.Module):
    def __init__(self, symbols: int = 256):
        super().__init__()
        self.enc_p = TextEncoder(symbols)
        self.enc_q = PosteriorEncoder()
        self.flow = Flow()
        self.dp = DurationPredictor()
        self.dec = Decoder()

    def forward(self, ids, id_lengths, picture, picture_lengths, segment: int = SEGMENT):
        """One look at a batch while learning."""
        text_mask = make_mask(id_lengths, ids.shape[1])
        mask = make_mask(picture_lengths, picture.shape[2])
        x, mean, log_spread = self.enc_p(ids, text_mask)
        hidden, log_spread_q = self.enc_q(picture, mask)
        moved = self.flow(hidden, mask)
        counts = self.fit(moved, mean, log_spread, id_lengths, picture_lengths)
        length_error = self.dp(x, text_mask, counts[:, None]).sum() / text_mask.sum()
        # Give every moment the mean and spread of the sound that is spoken there.
        index = self.spread(counts, picture.shape[2])
        mean, log_spread = (v.gather(2, index.expand(-1, CHANNELS, -1)) for v in (mean, log_spread))
        # KL divergence: how far apart are the text's and the recording's distributions?
        kl = log_spread - log_spread_q - 0.5 + 0.5 * (moved - mean) ** 2 * torch.exp(-2 * log_spread)
        kl = (kl * mask).sum() / mask.sum()
        room = (picture_lengths - segment).clamp_min(0)
        start = (torch.rand(len(ids), device=ids.device) * (room + 1)).long()
        place = start[:, None] + torch.arange(segment, device=ids.device)
        piece = hidden.gather(2, place[:, None].expand(-1, CHANNELS, -1))
        return self.dec(piece), start, kl, length_error

    @staticmethod
    @torch.no_grad()
    def fit(moved, mean, log_spread, id_lengths, picture_lengths):
        """The most likely number of moments for each sound."""
        weight = torch.exp(-2 * log_spread)
        score = (-0.5 * math.log(2 * math.pi) - log_spread - 0.5 * mean**2 * weight).sum(1)[:, :, None]
        score = score + (mean * weight).transpose(1, 2) @ moved - 0.5 * weight.transpose(1, 2) @ moved**2
        counts = np.zeros(mean.shape[::2], np.float32)
        for i, (table, s, t) in enumerate(zip(score.cpu().numpy(), id_lengths.tolist(), picture_lengths.tolist())):
            counts[i, :s] = align(table[:s, :t])
        return torch.from_numpy(counts).to(mean.device)

    @staticmethod
    def spread(counts, moments: int):
        """For every moment of time: the position of the sound that is spoken."""
        ends = torch.cumsum(counts, dim=1)[:, None, :]
        time = torch.arange(moments, device=counts.device)[None, :, None]
        return (time >= ends).sum(2).clamp(max=counts.shape[1] - 1)[:, None]

    def speak(self, ids, noise: float = 0.5, slow: float = 1.0, rhythm: float = 0.333):
        """Make the sound of one sentence (ids: 1 x s).

        noise: how far the voice may go from the mean; rhythm: the same for the lengths;
        slow: 1.2 speaks 20% slower.
        """
        text_mask = torch.ones_like(ids[:, None], dtype=torch.float32)
        x, mean, log_spread = self.enc_p(ids, text_mask)
        counts = torch.ceil(torch.exp(self.dp.draw(x, text_mask, rhythm)) * slow)[:, 0]
        index = self.spread(counts, counts.sum().long()).expand(-1, CHANNELS, -1)
        mean, log_spread = mean.gather(2, index), log_spread.gather(2, index)
        moved = mean + torch.randn_like(mean) * torch.exp(log_spread) * noise
        return self.dec(self.flow(moved, torch.ones_like(moved[:, :1]), back=True))[0, 0]


# ---------------------------------------------------------------------- Judge

class Listener(nn.Module):
    """Listens to every 1st, 2nd, 3rd, 5th, 7th or 11th value: different rhythms of the wave."""
    def __init__(self, period: int):
        super().__init__()
        self.period = period
        if period == 1:
            plan = [(1, 16, 15, 1, 1), (16, 64, 41, 4, 4), (64, 256, 41, 4, 16), (256, 1024, 41, 4, 64),
                    (1024, 1024, 41, 4, 256), (1024, 1024, 5, 1, 1)]
            convs = [nn.Conv1d(a, b, k, stride, k // 2, groups=g) for a, b, k, stride, g in plan]
            last = nn.Conv1d(1024, 1, 3, padding=1)
        else:
            sizes = (1, 32, 128, 512, 1024, 1024)
            convs = [nn.Conv2d(a, b, (5, 1), (3 if i < 4 else 1, 1), (2, 0))
                     for i, (a, b) in enumerate(zip(sizes, sizes[1:]))]
            last = nn.Conv2d(1024, 1, (3, 1), padding=(1, 0))
        self.convs, self.conv_post = nn.ModuleList(weight_norm(c) for c in convs), weight_norm(last)

    def forward(self, x):
        if self.period > 1:
            x = F.pad(x, (0, -x.shape[2] % self.period), mode="reflect")
            x = x.view(x.shape[0], 1, -1, self.period)
        heard = []
        for conv in self.convs:
            x = F.leaky_relu(conv(x), 0.1)
            heard.append(x)
        heard.append(self.conv_post(x))
        return heard


class Judge(nn.Module):
    """Six listeners. The last output of each is the score: near 1 means a real recording."""
    def __init__(self):
        super().__init__()
        self.discriminators = nn.ModuleList(Listener(p) for p in (1, 2, 3, 5, 7, 11))

    def forward(self, sound):
        return [listen(sound) for listen in self.discriminators]
