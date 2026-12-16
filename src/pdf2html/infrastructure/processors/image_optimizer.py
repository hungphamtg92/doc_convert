"""Image Optimizer & Asset Resolver post-processor."""

from __future__ import annotations

import base64
import re

from pdf2html.domain.interfaces import CancellationToken, IPostProcessor
from pdf2html.domain.models import ConversionContext, ProcessorMetadata

_IMG_TAG_RE = re.compile(r"<img\b([^>]*)>", re.IGNORECASE)


class ImageOptimizerProcessor(IPostProcessor):
    """Resolves image placeholders (inline Base64 vs external folder) & adds lazy loading."""

    @property
    def metadata(self) -> ProcessorMetadata:
        return ProcessorMetadata(
            key="image_optimizer",
            name="Image Asset Resolver & Lazy Load",
            description=(
                "Embeds images as Base64 data URIs or links them to an external "
                "assets folder, adding native browser lazy-loading attributes."
            ),
            default_order=20,
            default_enabled=True,
            version="1.0.0",
            author="Pdf2Html Studio",
        )

    def process(
        self,
        context: ConversionContext,
        cancel_token: CancellationToken | None = None,
    ) -> ConversionContext:
        if cancel_token:
            cancel_token.raise_if_cancelled()

        body = context.body_html
        assets_folder = f"{context.source_path.stem}_assets"

        for asset in context.assets:
            if not asset.inline_placeholder:
                continue
            if context.options.embed_images:
                b64 = base64.b64encode(asset.data).decode("ascii")
                replacement = f"data:{asset.mime_type};base64,{b64}"
            else:
                replacement = f"{assets_folder}/{asset.filename}"
            body = body.replace(asset.inline_placeholder, replacement)

        # Ensure images load smoothly without blocking rendering
        def _enhance_img(match: re.Match[str]) -> str:
            attrs = match.group(1)
            extra = ""
            if "loading=" not in attrs.lower():
                extra += ' loading="lazy"'
            if "decoding=" not in attrs.lower():
                extra += ' decoding="async"'
            return f"<img{attrs}{extra}>"

        context.body_html = _IMG_TAG_RE.sub(_enhance_img, body)
        return context
