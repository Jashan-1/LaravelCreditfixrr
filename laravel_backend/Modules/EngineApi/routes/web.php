<?php

use Illuminate\Support\Facades\Route;
use Modules\EngineApi\Http\Controllers\EngineApiController;

Route::middleware(['auth', 'verified'])->group(function () {
    Route::resource('engineapis', EngineApiController::class)->names('engineapi');
});
