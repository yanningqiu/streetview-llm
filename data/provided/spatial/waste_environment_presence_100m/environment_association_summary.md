# Waste vs Urban Environment (grid 100m - presence)

- Outcome metric: presence rate (images with detections / images)
- Analysed cells: 736
- Mean image count per cell: 445.9
- Predictor collinearity in the combined model was acceptable (max VIF 2.85).

## Best model by waste category

- Bulky waste: Surface + function indicators (AIC 5139.6)
- Cardboard: Surface + function indicators (AIC 4230.8)
- Garbage bag: Surface + function indicators (AIC 5252.5)
- Litter: Surface + function indicators (AIC 6072.6)
- Other: Surface + function indicators (AIC 3243.2)
- Total waste: Function indicators only (AIC 6593.4)

## Strongest combined-model effects

- Total waste: surface: Building share (IRR 1.022, q=0.387); function indicators: Food / Drink POI density (IRR 1.090, q=5.29e-09).
- Litter: surface: Water share (IRR 0.948, q=0.00618); function indicators: Food / Drink POI density (IRR 1.131, q=1.68e-14).
- Garbage bag: surface: Building share (IRR 1.298, q=1.92e-09); function indicators: BAG residential density (IRR 1.363, q=1.16e-21).
