//! The one error type. Its message says what to do next, and is printed as `git quilt: MESSAGE`.

use std::fmt;

#[derive(Debug)]
pub struct Error(pub String, pub bool);

pub type Result<T> = std::result::Result<T, Error>;

impl Error {
    pub fn new(message: impl Into<String>) -> Self {
        Error(message.into(), false)
    }

    /// The branch merges cleanly and the check then fails on the result: nothing was merged.
    pub fn check_failed(message: impl Into<String>) -> Self {
        Error(message.into(), true)
    }

    /// Git exits non-zero with no message when a search finds nothing; that is an answer, not a
    /// failure.
    pub fn is_silent(&self) -> bool {
        self.0.is_empty()
    }
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

impl std::error::Error for Error {}

impl From<std::io::Error> for Error {
    fn from(error: std::io::Error) -> Self {
        Error::new(error.to_string())
    }
}

impl From<serde_json::Error> for Error {
    fn from(error: serde_json::Error) -> Self {
        Error::new(error.to_string())
    }
}

/// `bail!("text {x}")` returns an error from the enclosing function.
#[macro_export]
macro_rules! bail {
    ($($arg:tt)*) => {
        return Err($crate::error::Error::new(format!($($arg)*)))
    };
}
