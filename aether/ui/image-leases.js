// Queue only. No image bytes, tokens or approvals belong in a saved preset.
export function imageTokens(options = {}) {
  const edit = options.edit;
  return [
    ...new Set(
      [options.initImage, edit?.mask, ...(edit?.guides || []).map((entry) => entry.image)].filter(
        Boolean,
      ),
    ),
  ];
}

export function stripImageInputs(options = {}) {
  const clean = { ...options };
  for (const key of ["initImage", "strength", "edit", "confirmUnknown"]) delete clean[key];
  return clean;
}

export async function pinImages(api, options = {}) {
  const original = imageTokens(options);
  const response = original.length
    ? await api("image-lease", { action: "pin", tokens: original })
    : null;
  const pinned = new Map(original.map((id, index) => [id, response.tokens[index]]));
  const lease = response?.lease;
  let released = false;
  return {
    map(input = {}) {
      if (released || imageTokens(input).some((id) => !pinned.has(id)))
        throw Error("The images changed. Review the render again.");
      const copy = structuredClone(input);
      if (copy.initImage) copy.initImage = pinned.get(copy.initImage);
      if (copy.edit?.mask) copy.edit.mask = pinned.get(copy.edit.mask);
      for (const guide of copy.edit?.guides || []) guide.image = pinned.get(guide.image);
      return copy;
    },
    async available() {
      if (released) return false;
      if (!lease) return true;
      const result = await api("image-lease", { action: "check", lease });
      return result.available === true && !released;
    },
    async release() {
      if (released) return;
      released = true;
      pinned.clear();
      if (lease) await api("image-lease", { action: "release", lease });
    },
  };
}
