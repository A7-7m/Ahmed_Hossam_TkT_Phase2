# Project Report — TkT Python Implementation

**Student:** Ahmed Hossam  
**ID:** 24030339  
**Course:** Introduction to Theoretical Computer Science

## 1. Introduction
This project implements a small Python demonstrator inspired by the TkT research paper. TkT aims to infer models that capture both the order of software events and the time spent in operations.

## 2. Input Data
The program receives timed execution traces. Each event contains an event type, an operation name, and a timestamp. `B` marks the beginning of an operation and `E` marks its end.

## 3. Trace Validation
The program checks three important trace rules:
- Timestamps do not go backwards.
- Every begin event has a matching end event.
- Nested operations end in the correct last-in, first-out order.

## 4. Proposed Implementation
The program follows an educational pipeline:
1. Load and validate the traces.
2. Normalize timestamps by setting the first event time to zero.
3. Build a prefix-tree model from the event sequences.
4. Merge states with matching k-futures using a simplified k-tail procedure.
5. Learn timing guards from observed minimum and maximum operation durations.
6. Check a new trace against the inferred sequence model and timing guards.

## 5. TA and EPTA Timing
For a TA timing view, an operation duration includes the time of its nested operations. For an EPTA-style timing view, the program uses a stack to subtract the duration of nested calls, giving the exclusive time of the outer operation.

## 6. Sample Results
The sample data contains three training traces and one test trace. The program learns timing ranges from the training traces and tests a slower payment operation. The expected behavior is that the event sequence remains valid while the timing check flags the payment duration as outside the learned range.

## 7. Limitations
This project is a simplified educational demonstrator, not the complete TkT research tool. In particular, its state merging is a compact k-tail-style approximation and its timing guards use observed min/max ranges. The full paper describes additional configurations, formal details, and experimental evaluation.

## 8. Conclusion
The implementation demonstrates how timed traces can be validated, generalized into a small event model, and checked for timing anomalies. It connects the theoretical ideas of automata, clocks, and stack-based nested-operation timing with a runnable Python program.

## Reference
F. Pastore, D. Micucci, M. Guzman, and L. Mariani, “TkT: Automatic Inference of Timed and Extended Pushdown Automata,” IEEE Transactions on Software Engineering, 2020. DOI: https://doi.org/10.1109/TSE.2020.2998527
