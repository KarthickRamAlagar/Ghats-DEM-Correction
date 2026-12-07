// Suggested Questions - Ask Your Data
//
// Every English answer here is taken directly from the actual
// precomputed EDA files, verified against the real 856,856-row
// golden dataset earlier in this project.
//
// Translations into Tamil, Kannada, Telugu, and Malayalam are
// machine-generated for this demo and have NOT been reviewed by a
// native speaker - same honest disclaimer as the proven ApexFi
// reference this pattern is adapted from. Verify before using in any
// live or graded presentation, especially technical/statistical terms.
//
// IMPORTANT: the ANSWER is always in English regardless of the
// question's language - same deliberate choice as ApexFi, since
// regional text-to-speech voices are unreliable and mixed-language
// answers would be confusing to read or hear.

export const LANGUAGES = [
  { code: "en-IN", label: "English" },
  { code: "ta-IN", label: "Tamil" },
  { code: "kn-IN", label: "Kannada" },
  { code: "te-IN", label: "Telugu" },
  { code: "ml-IN", label: "Malayalam" },
];

export const suggestedQuestions = [
  {
    question: "How many points are in the golden dataset?",
    answer: "The golden dataset contains 856,856 points, covering the whole Tamil Nadu study region. The live count is read from the server.",
    supportingData: [{ label: "Total points", value: "856,856" }],
    sql: "SELECT COUNT(*) AS total_points FROM golden_dataset",
    translations: {
      "ta-IN": { question: "கோல்டன் தரவுத்தொகுப்பில் எத்தனை புள்ளிகள் உள்ளன?" },
      "kn-IN": { question: "ಗೋಲ್ಡನ್ ಡೇಟಾಸೆಟ್‌ನಲ್ಲಿ ಎಷ್ಟು ಪಾಯಿಂಟ್‌ಗಳಿವೆ?" },
      "te-IN": { question: "గోల్డెన్ డేటాసెట్‌లో ఎన్ని పాయింట్లు ఉన్నాయి?" },
      "ml-IN": { question: "ഗോൾഡൻ ഡാറ്റാസെറ്റിൽ എത്ര പോയിന്റുകൾ ഉണ്ട്?" },
    },
  },
  {
    question: "How correlated are NDVI and EVI?",
    answer: "NDVI and EVI are very strongly correlated at 0.974 - confirming they carry largely redundant information, exactly as expected since both are vegetation indices built from overlapping spectral bands.",
    supportingData: [{ label: "Correlation", value: "0.974" }],
    sql: "SELECT CORR(ndvi, evi) AS correlation FROM golden_dataset",
    translations: {
      "ta-IN": { question: "NDVI மற்றும் EVI எவ்வளவு தொடர்புடையவை?" },
      "kn-IN": { question: "NDVI ಮತ್ತು EVI ಎಷ್ಟು ಪರಸ್ಪರ ಸಂಬಂಧ ಹೊಂದಿವೆ?" },
      "te-IN": { question: "NDVI మరియు EVI ఎంత సహसంబంధం కలిగి ఉన్నాయి?" },
      "ml-IN": { question: "NDVI ഉം EVI ഉം എത്രത്തോളം ബന്ധപ്പെട്ടിരിക്കുന്നു?" },
    },
  },
  {
    question: "What percentage of points have valid Sentinel-1 SAR coverage?",
    answer: "Only about 11.95% of points have valid Sentinel-1 SAR data - the rest is missing due to the satellite's narrow swath width not fully covering the study area, a known and documented limitation.",
    supportingData: [{ label: "Valid SAR coverage", value: "11.95%" }],
    sql: "SELECT ROUND(100.0 * COUNT(vv) / COUNT(*), 2) AS pct_valid FROM golden_dataset",
    translations: {
      "ta-IN": { question: "எத்தனை சதவீத புள்ளிகள் செல்லுபடியான Sentinel-1 SAR தரவைக் கொண்டுள்ளன?" },
      "kn-IN": { question: "ಎಷ್ಟು ಶೇಕಡಾ ಪಾಯಿಂಟ್‌ಗಳು ಮಾನ್ಯ Sentinel-1 SAR ಕವರೇಜ್ ಹೊಂದಿವೆ?" },
      "te-IN": { question: "ఎంత శాతం పాయింట్లకు చెల్లుబాటు అయ్యే Sentinel-1 SAR కవరేజ్ ఉంది?" },
      "ml-IN": { question: "എത്ര ശതമാനം പോയിന്റുകൾക്ക് സാധുവായ Sentinel-1 SAR കവറേജ് ഉണ്ട്?" },
    },
  },
  {
    question: "What is the correlation between slope and elevation error?",
    answer: "Slope correlates with elevation error at -0.441 - steeper terrain tends to show larger, more negative elevation errors, directly supporting this project's core hypothesis that terrain ruggedness drives DEM inaccuracy.",
    supportingData: [{ label: "Correlation", value: "-0.441" }],
    sql: "SELECT CORR(slope_deg, elevation_error_signed) AS correlation FROM golden_dataset",
    translations: {
      "ta-IN": { question: "சரிவுக்கும் உயர அளவு பிழைக்கும் இடையிலான தொடர்பு என்ன?" },
      "kn-IN": { question: "ಇಳಿಜಾರು ಮತ್ತು ಎತ್ತರದ ದೋಷದ ನಡುವಿನ ಸಂಬಂಧ ಏನು?" },
      "te-IN": { question: "వాలు మరియు ఎత్తు లోపం మధ్య సహసంబంధం ఏమిటి?" },
      "ml-IN": { question: "ചരിവും ഉയരത്തിലെ പിഴവും തമ്മിലുള്ള ബന്ധം എന്താണ്?" },
    },
  },
  {
    question: "What is the median elevation error?",
    answer: "The median elevation error is -2.55 meters, meaning CartoDEM's raw elevation is typically about 2.55 meters higher than the true ICESat-2 ground truth.",
    supportingData: [{ label: "Median error", value: "-2.55 m" }],
    sql: "SELECT MEDIAN(elevation_error_signed) AS median_error FROM golden_dataset",
    translations: {
      "ta-IN": { question: "நடு மதிப்பு உயர அளவு பிழை என்ன?" },
      "kn-IN": { question: "ಸರಾಸರಿ ಎತ್ತರದ ದೋಷ ಎಷ್ಟು?" },
      "te-IN": { question: "మధ్యస్థ ఎత్తు లోపం ఎంత?" },
      "ml-IN": { question: "മീഡിയൻ ഉയരത്തിലെ പിഴവ് എത്രയാണ്?" },
    },
  },
];