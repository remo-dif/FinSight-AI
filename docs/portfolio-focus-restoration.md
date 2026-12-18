# FinSight AI — Restoring keyboard focus in the case workflow

A WebKit test exposed a specific problem. When I closed a side panel, focus did not return to the button that had opened it. I expected to press Tab and continue from there. That regression gave me a concrete requirement for the FinSight AI case workflow: when an analyst closes a panel or returns from a case detail to the queue, they should be able to resume where they left off.

## The problem

FinSight AI is a fraud investigation workspace. An analyst opens a case, reviews its evidence, and returns to the queue to continue triage. On narrow screens, the queue and detail view alternate. If returning restores only the view, focus can be lost when an element disappears or start again from the beginning. In a long queue, the analyst has to find the case again before moving to the next one.

## Technical decisions

In the React workspace, the URL identifies the selected case. Opening a case moves focus to the detail heading. The browser’s Back button synchronizes the selection with its history. To return to the queue, the workspace remembers the case identifier and scroll position. If the case button is still present, it restores focus and scrolling. Otherwise, the queue heading provides a fallback navigation point.

I separated focus from scrolling because browsers can scroll automatically when an element receives focus. With `focus({ preventScroll: true })`, the interface can restore the scroll position and adjust it only if the button is outside the viewport or obscured by the header. To fix the WebKit regression, I updated the component to capture the trigger element when the button is activated. Once the panel mounts, `document.activeElement` may already point to an element inside it. On close, the component uses the saved reference to restore focus to the correct button.

## What I verified and what I would do differently

Playwright tests on mobile profiles verify that opening a case focuses the detail heading and that both browser history and the return-to-queue control restore focus to the case button. Automated checks also cover accessible panel names, focus containment, focus restoration, and visible keyboard focus indicators. The trade-off is maintaining explicit state to coordinate history, focus, and scrolling. Today, I would begin by testing the workflow with a keyboard and screen reader. I would open and close the panel, then return from the detail to the queue to check where navigation resumes and what is announced. I would then use automated tests to protect that behavior against regressions.

- **Screen readers:** repeat opening and closing panels and returning to the queue with NVDA and VoiceOver. Record announcements and focus positions after each step.
- **Native browser zoom at 200%:** check that the restored button remains visible, the header does not obscure focus, and the queue can be scrolled using the keyboard.
- **Queue contrast:** manually inspect the four initial cells that axe could not classify, along with those identified after scrolling. Record results for normal and selected states.

These manual checks remain pending. The published evidence covers the tested behavior and documented automated results. [Accessibility verification report](32-issue-14-accessibility-verification.md) · [Case workflow tests](../frontend/tests/e2e/accessibility/case-decision-hierarchy.spec.ts)
