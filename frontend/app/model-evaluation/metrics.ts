// Edit this file to fill in the evaluation page.
// Static presentation values only: no API requests, training, or recalculation.
// Initial numbers are copied from the previously completed milk pilot evaluation.
export const evaluation = {
  modelName: 'Penalized Poisson milk demand model',
  rSquared: 0.647,
  mae: 2.45,
  rmse: 2.96,
  baselineMae: 3.5353535353535355,
  baselineRSquared: 0.2609118317019977,
  baselineRmse: 4.206515713632342,
  quantityUnit: 'containers',
  trainingRows: 38,
  testRows: 18,
  testDates: 6,
  trainingPeriod: 'Through 19 September 2023',
  testingPeriod: '20–25 September 2023',
  validationMethod: 'Chronological holdout: earlier dates for training, later dates for testing.',
  predictionTarget: 'Daily 2% milk containers sold',
  baselineName: 'Mean sales by shelf-life group',
  interpretation: '', // Add your interpretation here.
  notes: '', // Add your evaluation notes here.
};
