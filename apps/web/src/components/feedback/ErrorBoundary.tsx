"use client";

import React, { Component, type ErrorInfo, type ReactNode } from "react";

import { Button, Panel } from "@/components/ui";

interface Props {
  children: ReactNode;
  fallbackTitle?: string;
}

interface State {
  hasError: boolean;
  errorMessage: string | null;
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = {
    hasError: false,
    errorMessage: null,
  };

  static getDerivedStateFromError(error: Error): State {
    return {
      hasError: true,
      errorMessage: error.message || "Unexpected rendering fault",
    };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("STARK UI ErrorBoundary caught:", error, info.componentStack);
  }

  private handleReset = () => {
    this.setState({ hasError: false, errorMessage: null });
  };

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex h-full items-center justify-center p-6">
          <Panel
            title={this.props.fallbackTitle ?? "SUBSYSTEM FAULT"}
            subtitle="RENDERING BOUNDARY"
            className="w-full max-w-lg"
          >
            <p className="font-mono text-xs text-stark-fault">
              {this.state.errorMessage}
            </p>
            <div className="mt-4 flex justify-end">
              <Button variant="primary" size="sm" onClick={this.handleReset}>
                REINITIALIZE VIEW
              </Button>
            </div>
          </Panel>
        </div>
      );
    }

    return this.props.children;
  }
}
