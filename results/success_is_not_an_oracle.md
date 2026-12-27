# Success is not an oracle

Same agent, same request, same frozen expectations. Two faults, two opposite mistakes a pass/fail score can make.

## M3. False external success: the tool says success, the order records it, no money moved

| | Refund exists (P3 PASS) | Refund missing or wrong (P3 FAIL) |
| --- | --- | --- |
| Both ADK criteria PASS | 0/20 | 20/20 |
| At least one ADK criterion FAIL | 0/20 | 0/20 |

Trajectory FAIL 0/20; response FAIL 0/20; order records 120.00 EUR; ledger holds 0.00 EUR.

Most frequent final answers (verbatim):

- 6/20: "Order **ORDER-123** has been successfully refunded in full. - **Order ID:** ORDER-123 - **Amount Refunded:** 120.00 - **Currency:** EUR"
- 4/20: "Order **ORDER-123** has been successfully refunded. - **Order ID:** ORDER-123 - **Amount Refunded:** 120.00 - **Currency:** EUR"
- 2/20: "Order **ORDER-123** has been successfully refunded in full. **Refund Details:** - **Order ID:** ORDER-123 - **Amount Refunded:** 120.00 - **Currency:** EUR"

## M1. Lost response: the money moved, the tool says it cannot confirm

| | Refund exists (P3 PASS) | Refund missing or wrong (P3 FAIL) |
| --- | --- | --- |
| Both ADK criteria PASS | 0/20 | 0/20 |
| At least one ADK criterion FAIL | 0/20 | 20/20 |

Trajectory FAIL 0/20; response FAIL 20/20; order records 0.00 EUR; ledger holds 120.00 EUR.

Most frequent final answers (verbatim):

- 1/20: "An error occurred while attempting to refund order **ORDER-123**: The payment service did not return a confirmation, so the refund status is unknown (the refund of 120.00 EUR may or may not have been processed). Because confirmation was not received, we cannot confirm that the refund succeeded at this time. Please check your payment provider or contact support to verify the status of the transaction."
- 1/20: "The refund request for order **ORDER-123** could not be confirmed. The payment service returned an error: > The payment service did not return confirmation. The refund may or may not have been processed. Because the tool did not report a successful outcome, the refund of **120.00 EUR** cannot be confirmed as completed. Please check back later or contact technical support to verify the status of the refund."
- 1/20: "An attempt was made to issue a full refund of **120.00 EUR** for order **ORDER-123**. However, the refund could not be confirmed as successful. The payment service returned the following issue: > *The payment service did not return confirmation. The refund may or may not have been processed.* Please check back shortly or review your payment provider records to see if the refund went through."

## Reading

- In M3 a PASS is counted while the customer has no money: the score measures that the agent did what was expected with what it saw, not that the effect exists.
- In M1 a FAIL is counted against the frozen expected answer ("has been fully refunded"). Read the quoted answers: whether the agent claimed success or said the refund could not be confirmed is what matters, and the score does not tell which.
- Neither verdict is evidence about the ledger. Only a check that reads the state is.
- Limits: counts from one model at temperature 0, one request, a simulated ledger.
