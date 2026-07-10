"""Django storage backend backed by Vercel Blob.

Vercel runs the app as a serverless function with a read-only, ephemeral
filesystem, so uploaded media (product photos) cannot be written to local disk.
This backend stores them in Vercel Blob instead and serves them from Blob's
public CDN.

It is activated automatically from ``settings`` whenever ``BLOB_READ_WRITE_TOKEN``
is present in the environment — which is exactly when a Blob store has been
connected to the Vercel project. Locally (no token) the app keeps using the
default filesystem storage, so nothing changes for development.

Design: the value stored in the database (the file "name") is the full public
Blob URL returned by the API. That makes ``url()`` a no-op and ``delete()`` a
direct delete-by-URL, and it means the app never has to reconstruct or guess the
store's public hostname. Uploads use ``addRandomSuffix`` so re-uploading a file
with the same name never overwrites an existing object.
"""

import os
from urllib.request import urlopen

from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible

import vercel_blob


@deconstructible
class VercelBlobStorage(Storage):
    """Store Django media files in Vercel Blob (public access)."""

    def __init__(self, token=None, add_random_suffix=True):
        # Falls back to the env var the Vercel Blob integration sets.
        self._token = token or os.environ.get("BLOB_READ_WRITE_TOKEN")
        self._add_random_suffix = add_random_suffix

    def _options(self, extra=None):
        opts = {"addRandomSuffix": "true" if self._add_random_suffix else "false"}
        if self._token:
            opts["token"] = self._token
        if extra:
            opts.update(extra)
        return opts

    # -- writing ----------------------------------------------------------
    def _save(self, name, content):
        content.seek(0)
        data = content.read()
        # The SDK derives the content type from the pathname's extension, which
        # ImageField names always have (e.g. products/foo.jpg).
        resp = vercel_blob.put(name, data, self._options())
        # The Blob API response carries the canonical public URL; store it as
        # the file's name so url() can return it verbatim.
        return resp["url"]

    def get_available_name(self, name, max_length=None):
        # Blob appends a random suffix, guaranteeing a unique object, so skip
        # the default exists()-based collision loop (it would cost an API call
        # per save and never trigger here).
        return name

    # -- reading ----------------------------------------------------------
    def url(self, name):
        # `name` is already the full public Blob URL.
        return name

    def _open(self, name, mode="rb"):
        # Public blobs are directly fetchable over HTTPS.
        with urlopen(name) as response:
            return ContentFile(response.read(), name=name)

    def exists(self, name):
        # get_available_name is overridden to never call this, and random
        # suffixes make collisions impossible, so nothing "exists" to block a save.
        return False

    def size(self, name):
        return vercel_blob.head(name, self._options()).get("size", 0)

    def delete(self, name):
        if name:
            vercel_blob.delete(name, self._options())
