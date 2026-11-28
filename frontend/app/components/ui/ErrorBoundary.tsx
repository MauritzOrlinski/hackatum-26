import { Component, type ReactNode } from "react";

interface Props {
  /** Shown instead of the children after an error; nothing by default. */
  fallback?: ReactNode;
  /** Change this to try the children again (a new selection, say). */
  resetKey?: unknown;
  children: ReactNode;
}

/**
 * Keeps an error in one part of a page from taking the whole page down: the part
 * disappears (or shows `fallback`) and the rest keeps working.
 */
export class ErrorBoundary extends Component<Props, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: unknown) {
    console.error(error);
  }

  componentDidUpdate(previous: Props) {
    if (this.state.failed && previous.resetKey !== this.props.resetKey) {
      this.setState({ failed: false });
    }
  }

  render() {
    return this.state.failed
      ? (this.props.fallback ?? null)
      : this.props.children;
  }
}
