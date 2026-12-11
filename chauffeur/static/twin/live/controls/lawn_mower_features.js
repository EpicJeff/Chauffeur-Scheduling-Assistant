// HA LawnMowerEntityFeature bits, shared by the card and zone bar.
export const mowerSupports = (state, bit) => !!(Number(state?.attributes?.supported_features) & bit);
